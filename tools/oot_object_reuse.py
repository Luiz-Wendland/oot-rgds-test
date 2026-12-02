"""Strict, private compile-cache lookup for preprocessed C translation units."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import struct

from elfmini import Elf

SCHEMA = 1
# An assembler can read files that are not part of the preprocessor stream.
# Decline any inline asm rather than guessing which directives it may use.
INLINE_ASM = re.compile(rb"\b(?:asm|__asm|__asm__)\b")
SHA = re.compile(r"[0-9a-f]{64}")
GIT = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def json_digest(value):
    return hashlib.sha256(json.dumps(value, separators=(",", ":"), sort_keys=True).encode()).hexdigest()


def toolchain_identity(cc):
    """Fingerprint only a direct GCC, including Bootlin's multicall wrapper."""
    if len(cc) != 1 or not Path(cc[0]).name.endswith("gcc"):
        return None
    try:
        driver = Path(shutil.which(cc[0]) or cc[0]).absolute()
        def query(arg):
            return subprocess.check_output([str(driver), arg], text=True).strip()

        tools = [driver]
        # Bootlin forwards to the genuine GCC based on argv[0].
        if driver.resolve().name == "toolchain-wrapper":
            real = driver.with_name(driver.name + ".br_real")
            if not real.is_file() and driver.is_symlink():
                real = driver.with_name(Path(os.readlink(driver)).name + ".br_real")
            if not real.is_file():
                return None
            tools.append(real)
        elif "gcc" not in driver.resolve().name:
            return None
        for name in ("cc1", "as"):
            value = query("-print-prog-name=" + name)
            tool = Path(shutil.which(value) or value)
            if not tool.is_absolute() or not tool.is_file():
                return None
            tools.append(tool)
        return json_digest({"tools": [(str(p), str(p.resolve()), digest(p)) for p in tools],
                            "specs": query("-dumpspecs"), "target": query("-dumpmachine"),
                            "environment": {k: os.getenv(k) for k in (
                                "PATH", "GCC_EXEC_PREFIX", "COMPILER_PATH", "GCC_COMPARE_DEBUG",
                                "LD_PRELOAD", "LD_LIBRARY_PATH", "SOURCE_DATE_EPOCH")}})
    except (OSError, subprocess.CalledProcessError):
        return None


def input_identity(lowered, flags, toolchain, kind, rel):
    if toolchain is None or INLINE_ASM.search(lowered):
        return None
    # All -I options are already consumed by GCC -E. This object compiles the
    # resulting .i, not original headers. Keep every remaining option exact.
    codegen = [f for f in flags if not f.startswith("-I")]
    return json_digest((SCHEMA, toolchain, kind, rel, codegen, hashlib.sha256(lowered).hexdigest()))


def check_object(obj):
    elf = Elf(obj)
    if (elf.bits != 64 or elf.e != "<" or
        int.from_bytes(elf.data[16:18], "little") != 1 or
        int.from_bytes(elf.data[18:20], "little") != 183):
        raise ValueError("expected a relocatable AArch64 ELF64 object")
    return hashlib.sha256(elf.data).hexdigest()


class Previous:
    def __init__(self, path):
        self.path = path.resolve(strict=True) if path is not None else None
        self.port = None
        self.items = {}
        if path is None:
            return
        r = json.loads((path / "compile-report.json").read_text())
        if r.get("per_unit_reuse_schema") != SCHEMA:
            return  # An honest old report has no evidence for cross-revision reuse.
        if not GIT.fullmatch(str(r.get("port", ""))) or not isinstance(r.get("results"), list):
            raise ValueError("invalid previous compile report")
        self.port = r["port"]
        for it in r["results"]:
            index = (it["kind"], it["source"])
            if index in self.items:
                raise ValueError("duplicate translation unit in previous compile report")
            self.items[index] = it

    def copy(self, obj, kind, rel, key, record_count):
        if key is None:
            return None
        row = self.items.get((kind, rel), {})
        expected = Path("objects") / kind / Path(rel).with_suffix(".o")
        if (not row.get("ok") or row.get("input_sha256") != key or
            row.get("object") != expected.as_posix() or
            row.get("static_fixups") != record_count or not SHA.fullmatch(str(row.get("sha256", "")))):
            return None
        origin = row.get("compiled_at_port", self.port)
        if not GIT.fullmatch(str(origin)):
            return None
        prior = self.path / expected
        try:
            if not prior.resolve(strict=True).is_relative_to(self.path):
                return None
            if check_object(prior) != row["sha256"]:
                return None
            shutil.copyfile(prior, obj)
            saved = check_object(obj)
            if saved == row["sha256"]:
                return saved, origin
        except (OSError, ValueError, struct.error):
            pass
        obj.unlink(missing_ok=True)
        return None
