#!/usr/bin/env python3
"""ROM-free LP64 header/ABI check against the pinned original decomp."""
import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PIN = "62a67e2fecc66386f054973d9557dc327da90e30"
DEFS = [
    "-D_LANGUAGE_C", "-DCOMPILER_GCC", "-DNON_MATCHING", "-DAVOID_UB",
    "-DPLATFORM_N64=1", "-DPLATFORM_GC=0", "-DPLATFORM_IQUE=0",
    "-DOOT_VERSION=NTSC_1_1", "-DOOT_REVISION=1", "-DOOT_REGION=REGION_US",
    "-DLIBULTRA_VERSION=LIBULTRA_VERSION_I", "-DLIBULTRA_PATCH=1",
    "-DDEBUG_FEATURES=0", "-DNDEBUG", "-DF3DEX_GBI_2",
    "-DMML_VERSION=MML_VERSION_OOT", "-D_MIPS_ISA_MIPS2=2",
    "-D_MIPS_ISA=_MIPS_ISA_MIPS2", "-D_ABIO32=1", "-D_MIPS_SIM=_ABIO32",
    "-D_MIPS_SZINT=32", "-D_MIPS_SZLONG=32", "-D_MIPS_SZPTR=32",
]


def revision(oot):
    result = subprocess.run(["git", "-C", str(oot), "rev-parse", "HEAD"],
                            check=True, text=True, capture_output=True).stdout.strip()
    if result != PIN:
        raise SystemExit(f"expected decomp {PIN}, got {result}")
    return result


def compiler(cc):
    result = subprocess.run(cc + ["-dumpmachine"], check=True, text=True,
                            capture_output=True).stdout.strip()
    if not result.startswith("aarch64"):
        raise SystemExit(f"expected AArch64 compiler, got {result}")
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("oot", type=Path)
    p.add_argument("--cc", default=os.environ.get("CC", "aarch64-linux-gnu-gcc"))
    p.add_argument("--nm", default=os.environ.get("NM", "aarch64-linux-gnu-nm"))
    p.add_argument("--report", type=Path, required=True)
    a = p.parse_args()
    oot = a.oot.resolve()
    rev = revision(oot)
    cc = shlex.split(a.cc)
    machine = compiler(cc)
    with tempfile.TemporaryDirectory(prefix="oot-arm64-abi-") as tmp:
        inc = Path(tmp) / "include"
        shutil.copytree(oot / "include", inc)
        flags = ["-std=gnu11", "-nostdinc", "-I" + str(inc),
                 "-I" + str(inc / "libc"), *DEFS]
        source = ROOT / "tests" / "arm64_abi.c"
        obj = Path(tmp) / "abi.o"
        cmd = cc + flags + ["-c", str(source), "-o", str(obj)]
        original = subprocess.run(cmd, text=True, capture_output=True)
        if original.returncode == 0:
            raise SystemExit("unpatched LP64 headers unexpectedly pass; inspect the ABI guard")
        subprocess.run(["python3", str(ROOT / "tools" / "oot-arm64-patch.py"), str(inc)],
                       check=True)
        subprocess.run(cmd, check=True)
        subprocess.run(cc + flags + ["-I" + str(ROOT / "port/audio"), "-c",
                       str(ROOT / "tests/arm64_audio_abi.c"), "-o", str(Path(tmp) / "audio-abi.o")], check=True)
        nm = subprocess.run(shlex.split(a.nm) + ["-S", "--defined-only", str(obj)],
                            check=True, text=True, capture_output=True).stdout
        sizes = {}
        for line in nm.splitlines():
            m = re.fullmatch(r"\s*[0-9a-fA-F]+\s+([0-9a-fA-F]+)\s+\w\s+abi_(\w+)\s*", line)
            if m:
                sizes[m[2]] = int(m[1], 16) - 1
        if len(sizes) != 9 or sizes.get("ostask_pointer") != 8:
            raise SystemExit(f"missing/invalid ABI symbols: {sizes}")
        report = {
            "decomp": rev, "compiler_target": machine,
            "unpatched_rejected": True, "fixed_width_checks_passed": True,
            "sizes_and_offsets": sizes,
            "remaining": ["pointer-bearing ROM assets", "soundfont relocation",
                          "live framebuffer ownership", "game compilation/link/boot"],
        }
        a.report.parent.mkdir(parents=True, exist_ok=True)
        a.report.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
