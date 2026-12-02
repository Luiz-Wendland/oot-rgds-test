"""Private input/command receipt. Verification never executes recorded commands."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from oot_build_gates import source_state

SCHEMA = 1
ENV_NAMES = ("PATH", "GCC_EXEC_PREFIX", "COMPILER_PATH", "LIBRARY_PATH",
             "LD_LIBRARY_PATH", "LD_PRELOAD", "LDEMULATION", "GNUTARGET",
             "SOURCE_DATE_EPOCH")
SHA256 = re.compile(r"[0-9a-f]{64}")


def digest(path):
    if not path.is_file():
        raise ValueError(f"not a regular file: {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


class Plan:
    def __init__(self, path, metadata):
        self.path = path
        self.data = {"schema": SCHEMA, "status": "preparing", "metadata": metadata,
                     "environment": {k: os.environ.get(k) for k in ENV_NAMES},
                     "cwd": str(Path.cwd()), "inputs": [], "link_objects": [],
                     "commands": {}, "outputs": {}}
        self._seen = set()

    def track(self, path, role, *, sha=None):
        path = Path(path).absolute()
        key = (str(path), role)
        if key not in self._seen:
            self.data["inputs"].append({"path": str(path), "resolved": str(path.resolve(strict=True)),
                                       "role": role, "sha256": sha or digest(path)})
            self._seen.add(key)

    def command(self, phase, argv):
        self.data["commands"][phase] = argv
        self.write()

    def write(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2) + "\n")
        tmp.chmod(0o600)
        tmp.replace(self.path)


def track_toolchain(plan, cc, objcopy):
    def command_file(arg):
        path = shutil.which(arg)
        if path is None:
            raise ValueError(f"cannot locate toolchain executable: {arg}")
        return Path(path).absolute()

    driver = command_file(cc[0])
    plan.track(driver, "compiler")
    plan.track(command_file(objcopy[0]), "objcopy")
    if driver.resolve().name == "toolchain-wrapper":
        real = driver.with_name(driver.name + ".br_real")
        if not real.is_file() and driver.is_symlink():
            real = driver.with_name(Path(os.readlink(driver)).name + ".br_real")
        plan.track(real, "GCC behind SDK wrapper")

    def query(arg):
        return subprocess.check_output(cc + [arg], text=True).strip()

    for prog in ("ld", "collect2", "cc1", "as"):
        plan.track(command_file(query("-print-prog-name=" + prog)), "toolchain " + prog)
    for lib in ("crt1.o", "crti.o", "crtn.o", "crtbegin.o", "crtend.o",
                "crtbeginT.o", "libc.so", "libc.a", "libgcc.a", "libgcc_eh.a",
                "libgcc_s.so", "libm.so", "libm.a", "libpthread.a", "libdl.a", "librt.a"):
        path = Path(query("-print-file-name=" + lib))
        if path.is_file():
            plan.track(path, "toolchain " + lib)


def check_plan(path):
    data = json.loads(path.read_text())
    if data.get("schema") != SCHEMA or not data.get("inputs"):
        raise ValueError("invalid relink plan schema or empty input list")
    issues = []
    if data.get("status") != "verified":
        issues.append(f"previous link did not finish validation: {data.get('status')}")
    if data.get("cwd") != str(Path.cwd()):
        issues.append(f"working directory changed: recorded {data.get('cwd')}")
    if set(data["environment"]) != set(ENV_NAMES):
        raise ValueError("invalid relink environment record")
    for key in ENV_NAMES:
        if os.environ.get(key) != data["environment"][key]:
            issues.append(f"environment changed: {key}")
    if set(data["commands"]) != {"discovery", "final"}:
        issues.append("both linker commands were not recorded")
    for row in data.get("checkouts", []):
        label = f"{row['role']}: {row['path']}"
        try:
            head = subprocess.check_output(["git", "-C", row["path"], "rev-parse", "HEAD"],
                                           stderr=subprocess.DEVNULL, text=True).strip()
            if head != row["revision"]:
                issues.append(f"revision changed: {label} ({row['revision']} -> {head})")
        except (OSError, subprocess.CalledProcessError):
            issues.append(f"checkout unavailable: {label}")
    for key, path in data.get("build_checkouts", {}).items():
        if source_state(Path(path)) != data["build_sources"][key]:
            issues.append(f"source contents changed: {key} ({path})")
    for row in data["inputs"]:
        p = Path(row["path"])
        if not p.is_absolute() or not SHA256.fullmatch(row["sha256"]):
            raise ValueError("malformed input identity")
        label = f"{row['role']}: {p}"
        try:
            if str(p.resolve(strict=True)) != row["resolved"]:
                issues.append(f"target changed: {label}")
            elif digest(p) != row["sha256"]:
                issues.append(f"content changed: {label}")
        except (OSError, RuntimeError, ValueError):
            issues.append(f"missing or unreadable: {label}")
    return data, issues
