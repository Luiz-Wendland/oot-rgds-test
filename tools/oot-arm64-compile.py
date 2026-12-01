#!/usr/bin/env python3
"""Compile-only AArch64 bring-up of the real game and host runtime.

Uses the same pinned, locally prepared decomp as the ARM32 port. Creates a
new isolated output directory; never links/runs a game or packages ROM data.
A successful object build does NOT certify ROM asset layout compatibility.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

from elfmini import Elf
# File is deliberately a script (hyphens); share its compiler flags/helpers
# without importing or executing its CLI.
import runpy
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
abi = runpy.run_path(str(HERE / "arm64-abi-check.py"))
PIN, DEFS = abi["PIN"], abi["DEFS"]

EXCLUDED = re.compile(
    r"^src/(n64dd|libleo|gcc_fix|libgcc|libc)/|^src/libultra/(os|io|bb)/|"
    r"^src/libultra/libc/(string|ldiv)\.c$|fault_gc|__osMalloc_gc|"
    r"^src/boot/(build|driverominit)\.c$|^src/audio/internal/os\.c$|"
    r"^src/libc64/sprintf\.c$|^src/libu64/(loadfragment2_n64|loadfragment2_gc|load_gc|relocation_gc)\.c$"
)
VI_TABLE = re.compile(r"^src/libultra/io/(vimode|vitbl)")
ERROR = re.compile(r"(?:fatal )?error:\s*(.*)")


def game_files(oot):
    build = oot / "build" / "ntsc-1.1"
    if not (build / "src").is_dir():
        raise SystemExit("prepare the local ntsc-1.1 reference build first")
    candidates = sorted(
        p.relative_to(build).with_suffix(".c").as_posix()
        for p in (build / "src").rglob("*.o")
    )
    selected = [p for p in candidates
                if (oot / p).is_file() and (not EXCLUDED.search(p) or VI_TABLE.search(p))]
    if not selected:
        raise SystemExit("no reference game object list; do not guess source inventory")
    return selected


def category(log):
    low = log.lower()
    if "initializer element is not constant" in low or "initializer is not a compile-time constant" in low:
        return "static-pointer-or-constant"
    if "no such file or directory" in low or "file not found" in low:
        return "missing-header-or-generated-input"
    if "incompatible pointer" in low or "conflicting types" in low:
        return "host-guest-type"
    if "static assertion" in low or "size of array" in low:
        return "layout"
    if "unknown register" in low or "unknown mnemonic" in low or "impossible constraint" in low:
        return "architecture-assembly"
    return "other"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("oot", type=Path, help="local prepared zeldaret/oot")
    p.add_argument("--out", type=Path, required=True, help="new private directory outside the checkout")
    p.add_argument("--cc", default=os.environ.get("CC", "aarch64-linux-gnu-gcc"))
    p.add_argument("--nm", default=os.environ.get("NM", "aarch64-linux-gnu-nm"))
    p.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    p.add_argument("--scope", choices=("all", "game", "platform"), default="all")
    a = p.parse_args()
    if not 1 <= a.jobs <= 32:
        p.error("--jobs must be 1..32")
    oot, out = a.oot.resolve(), a.out.resolve()
    rev = abi["revision"](oot)
    cc = shlex.split(a.cc)
    machine = abi["compiler"](cc)
    if out == oot or out.is_relative_to(oot) or out == ROOT or out.is_relative_to(ROOT):
        p.error("output must be outside both source checkouts")
    games = game_files(oot)
    out.mkdir(parents=True, exist_ok=False)
    tree = out / "tree"
    logs = out / "logs"
    objs = out / "objects"
    logs.mkdir()
    objs.mkdir()
    # ABI test first, in an independent private header copy.
    subprocess.run([sys.executable, str(HERE / "arm64-abi-check.py"), str(oot),
                    "--cc", a.cc, "--nm", a.nm, "--report", str(out / "abi.json")],
                   check=True)
    # The established endian/game patches run only on generated source copies.
    subprocess.run([sys.executable, str(HERE / "oot-patch.py"), str(oot), str(tree)], check=True)
    subprocess.run([sys.executable, str(HERE / "oot-arm64-patch.py"), str(tree / "include")], check=True)
    tasks = []
    build = oot / "build" / "ntsc-1.1"
    if a.scope in ("all", "game"):
        for rel in games:
            source = tree / rel if (tree / rel).is_file() else oot / rel
            flags = [
                "-std=gnu90", "-nostdinc", "-fno-builtin", "-fwrapv", "-fno-common",
                "-funsigned-char", *DEFS,
                "-I" + str(tree), "-I" + str(tree / "include"), "-I" + str(tree / "include" / "libc"),
                "-I" + str(build), "-I" + str(oot), "-I" + str(oot / "extracted" / "ntsc-1.1"),
                "-I" + str((oot / rel).parent),
            ]
            tasks.append(("game", rel, source, flags, oot))
    if a.scope in ("all", "platform"):
        # Native host headers precede the patched N64 headers here.
        # First gate is the existing headless HLE/software path. Device
        # ARMv7/DRM/audio code and RGDS64 replacement are separate gates.
        paths = sorted(p for pattern in ("platform/*.c", "port/*.c", "port/gfx/*.c", "port/audio/*.c")
                       for p in ROOT.glob(pattern))
        for source in paths:
            rel = source.relative_to(ROOT).as_posix()
            flags = ["-std=gnu99", "-D_LANGUAGE_C", "-DF3DEX_GBI_2",
                     "-U__ARM_NEON", "-U__ARM_NEON__", "-ffp-contract=off",
                     "-I" + str(ROOT / "platform"), "-I" + str(ROOT / "port"),
                     "-idirafter", str(tree / "include")]
            tasks.append(("platform", rel, source, flags, ROOT))
    common = ["-O2", "-mcpu=cortex-a55", "-fno-strict-aliasing", "-fno-pie"]
    manifest = [{"kind": k, "source": rel} for k, rel, *_ in tasks]
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    def compile_one(task):
        kind, rel, source, flags, cwd = task
        obj = (objs / kind / rel).with_suffix(".o")
        log = (logs / kind / rel).with_suffix(".log")
        obj.parent.mkdir(parents=True, exist_ok=True)
        log.parent.mkdir(parents=True, exist_ok=True)
        cmd = cc + common + flags + ["-c", str(source), "-o", str(obj)]
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace")
        msg = proc.stdout + proc.stderr
        log.write_text(shlex.join(cmd) + "\n" + msg)
        result = {"kind": kind, "source": rel, "ok": False, "log": str(log.relative_to(out))}
        if proc.returncode == 0:
            try:
                elf = Elf(obj)
                # e_machine = EM_AARCH64 (183), little-endian ELF64.
                if elf.bits != 64 or elf.e != "<" or int.from_bytes(elf.data[18:20], "little") != 183:
                    raise ValueError("unexpected ELF architecture")
                result["ok"] = True
            except (OSError, ValueError) as e:
                result.update(category="invalid-object", first_error=str(e))
        else:
            match = ERROR.search(msg)
            result.update(category=category(msg), first_error=match[1] if match else msg[-500:])
        return result

    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        results = list(pool.map(compile_one, tasks))
    groups = {}
    for result in results:
        if not result["ok"]:
            key = result["category"]
            groups[key] = groups.get(key, 0) + 1
    report = {
        "decomp": rev, "compiler_target": machine, "scope": a.scope,
        "seconds": round(time.monotonic() - start, 2),
        "compiled": sum(r["ok"] for r in results), "total": len(results),
        "failures": groups, "results": results,
        "linked": False, "booted": False, "rgds64_integrated": False,
    }
    (out / "compile-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"AArch64 objects: {report['compiled']}/{report['total']}; failures={groups}")
    print(f"Local report: {out / 'compile-report.json'}")
    print("No game link/boot attempted. ROM/asset ABI gate remains.")
    return int(bool(groups))


if __name__ == "__main__":
    sys.exit(main())
