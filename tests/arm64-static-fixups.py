#!/usr/bin/env python3
"""Real AArch64 compiler+linker, no ROM or extracted assets."""
import argparse
import runpy
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from elfmini import Elf
p = argparse.ArgumentParser()
p.add_argument("oot", type=Path)
p.add_argument("--cc", default="aarch64-linux-gnu-gcc")
args = p.parse_args()
abi = runpy.run_path(str(root / "tools/arm64-abi-check.py"))
tool = runpy.run_path(str(root / "tools/oot-arm64-fixups.py"))
patch = runpy.run_path(str(root / "tools/oot-arm64-patch.py"))
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    inc = work / "include"
    shutil.copytree(args.oot / "include", inc)
    patch["patch_headers"](inc)
    src = work / "fixture.c"
    src.write_text("""
#include "ultra64/ultratypes.h"
#include "ultra64/gbi.h"
static Vtx v[3];
static Gfx nested[] = { gsSPEndDisplayList() };
const Gfx fixture[] = {
    gsSPVertex(v, 3, 0),
    gsSPDisplayList(nested),
    gsDPSetTextureImage(G_IM_FMT_RGBA, G_IM_SIZ_16b, 1, 0x06001234),
    gsSPEndDisplayList(),
};
_Static_assert(sizeof(Gfx)==8, "wire stride");
""")
    flags = ["-std=gnu11", "-nostdinc", "-fno-pie", "-I"+str(inc), "-I"+str(inc/"libc"), *abi["DEFS"]]
    pp = subprocess.check_output([args.cc, *flags, "-DOOT_ARM64_STATIC_FIXUPS", "-E", "-P", str(src)], text=True)
    lowered, count = tool["lower"](pp)
    assert count == 3, count
    i = work / "fixture.i"
    i.write_text(lowered)
    obj = work / "fixture.o"
    subprocess.run([args.cc, "-std=gnu11", "-fno-pie", "-c", str(i), "-o", str(obj)], check=True)
    raw, patched = work / "raw.elf", work / "patched.elf"
    subprocess.run([args.cc, "-nostdlib", "-static", "-no-pie", "-Wl,-Ttext-segment=0x80400000",
                    "-Wl,-e,0", str(obj), "-o", str(raw)], check=True)
    assert tool["patch_elf"](raw, patched) == 3
    e = Elf(patched)
    sym = {n: (v, sz, sh) for n, v, sz, _, _, sh in e.symbols()}
    value, size, section = sym["fixture"]
    assert size == 32
    sec = e.sections[section]
    data = e.data[sec.off+value-sec.addr:sec.off+value-sec.addr+size]
    words = struct.unpack("<8I", data)
    assert words[1] == sym["v"][0]
    assert words[3] == sym["nested"][0]
    assert words[5] == 0x06001234
    for malformed in ("void f(void) { Gfx local[] = {{ 0, __oot_static_guest(1) }}; }",
                      "Gfx a[] = { [3] = { 0, __oot_static_guest(1) }};"):
        try:
            tool["lower"](malformed)
        except ValueError:
            pass
        else:
            raise AssertionError("unsafe initializer accepted")
print("AArch64 static Gfx full-width relocation and fixed 8-byte commands passed")
