#!/usr/bin/env python3
"""Apply the native patches to real pinned donor sources without ROM assets."""
import pathlib
import runpy
import shutil
import subprocess
import sys
import tempfile
root=pathlib.Path(__file__).resolve().parents[1]
oot=pathlib.Path(sys.argv[1]).resolve()
abi=runpy.run_path(str(root/"tools/arm64-abi-check.py"))
abi["revision"](oot)
with tempfile.TemporaryDirectory() as d:
    tree=pathlib.Path(d)/"tree"
    shutil.copytree(oot/"include",tree/"include")
    subprocess.run([sys.executable,str(root/"tools/oot-arm64-patch.py"),str(tree/"include")],check=True)
    # Apply the existing little-endian command macro convention.
    p=tree/"include/command_macros_base.h"
    s=p.read_text()
    s=s.replace("_SHIFTL(a, 24, 8) | _SHIFTL(b, 16, 8) | _SHIFTL(c, 8, 8) | _SHIFTL(d, 0, 8)",
                "_SHIFTL(a, 0, 8) | _SHIFTL(b, 8, 8) | _SHIFTL(c, 16, 8) | _SHIFTL(d, 24, 8)")
    p.write_text(s)
    for script in ("oot-arm64-audio.py","oot-arm64-asset-patch.py"):
        runpy.run_path(str(root/"tools"/script))["apply"](oot,tree)
    flags=["aarch64-linux-gnu-gcc","-std=gnu11","-nostdinc","-fno-builtin","-fno-pie",
           "-I"+str(tree/"include"),"-I"+str(tree/"include/libc"),"-I"+str(root/"port"),
           "-I"+str(root/"port/audio"),"-I"+str(oot),*abi["DEFS"]]
    subprocess.run(flags+["-static","-no-pie",str(root/"tests/native-scene-abi.c"),"-o",str(tree/"scene-test")],check=True)
    subprocess.run(["qemu-aarch64",str(tree/"scene-test")],check=True)
    # Compile real patched sources; this catches hook signatures as well as anchors.
    for rel in ("src/audio/internal/load.c","src/audio/internal/heap.c","src/buffers/audio_heap.c",
                "src/boot/z_std_dma.c","src/dmadata/dmadata.c"):
        subprocess.run(flags+["-Wno-int-to-pointer-cast","-Wno-pointer-to-int-cast",
                         "-c",str(tree/rel),"-o",str(tree/(pathlib.Path(rel).stem+".o"))],check=True)
print("Native scene ABI and original audio/DMA source integration compiled")
