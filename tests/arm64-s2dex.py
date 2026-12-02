#!/usr/bin/env python3
"""Focused ROM-free S2DEX producer and ABI regression for issue #2."""
import pathlib
import runpy
import shutil
import signal
import subprocess
import sys
import tempfile

root = pathlib.Path(__file__).resolve().parents[1]
oot = pathlib.Path(sys.argv[1]).resolve()
abi = runpy.run_path(str(root / "tools/arm64-abi-check.py"))
abi["revision"](oot)
with tempfile.TemporaryDirectory(prefix="oot-s2dex-") as d:
    tree = pathlib.Path(d)
    inc = tree / "include"
    shutil.copytree(oot / "include", inc)
    subprocess.run([sys.executable, str(root / "tools/oot-arm64-patch.py"), str(inc)], check=True)
    patch_room = runpy.run_path(str(root / "tools/oot-arm64-asset-patch.py"))["patch_room"]
    room = patch_room((oot / "src/code/z_room.c").read_text())
    guard = "u32 imageAddress = OOT_DYNAMIC_GUEST(tex);"
    decode = "Room_DecodeJpeg(SEGMENTED_TO_VIRTUAL(tex));"
    write = "bg->b.imagePtr = imageAddress;"
    assert room.count(guard) == room.count(decode) == room.count(write) == 1
    assert room.index(guard) < room.index(decode) < room.index(write)
    assert "bg->b.imagePtr = tex;" not in room
    flags = ["aarch64-linux-gnu-gcc", "-std=gnu11", "-nostdinc",
             "-I" + str(inc), "-I" + str(inc / "libc"), *abi["DEFS"]]
    # Compile real donor guS2DInitBg with the same generated headers as the game.
    exe = tree / "s2dex-test"
    subprocess.run(flags + ["-O2", "-static", "-fno-pie", "-no-pie",
                           str(root / "tests/arm64-s2dex.c"),
                           str(oot / "src/libultra/gu/us2dex.c"), "-o", str(exe)], check=True)
    subprocess.run(["qemu-aarch64", str(exe)], cwd=tree, check=True, timeout=12)
    bad = subprocess.run(["qemu-aarch64", str(exe), "overflow"], cwd=tree, timeout=12)
    if bad.returncode not in (-signal.SIGTRAP, 128 + signal.SIGTRAP):
        raise AssertionError(f"unrepresentable texture address did not trap: {bad.returncode}")
print("S2DEX segmented guest address, overflow trap and real guS2DInitBg passed")
