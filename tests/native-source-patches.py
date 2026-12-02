#!/usr/bin/env python3
"""Apply the native patches to real pinned donor sources without ROM assets."""
import pathlib
import runpy
import shutil
import signal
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
    runpy.run_path(str(root/"tools/oot-arm64-audio-dma.py"))["apply"](tree)
    # Check the S2DEX producer was patched in the generated source tree.
    room = (tree/"src/code/z_room.c").read_text()
    assert "u32 imageAddress = OOT_DYNAMIC_GUEST(tex);" in room
    assert "bg->b.imagePtr = imageAddress;" in room
    assert "Room_DecodeJpeg(SEGMENTED_TO_VIRTUAL(tex));" in room
    thread = (tree/"src/audio/internal/thread.c").read_text()
    load = (tree/"src/audio/internal/load.c").read_text()
    assert "AudioThread_ProcessCmds((u32)(uintptr_t)commandMessage);" in thread
    assert "payload = (u32)(uintptr_t)loadMessage;" in thread
    assert "gAudioCtx.specId != (s32)(u32)(uintptr_t)resetMessage" in thread
    assert "preloadIndex = (u32)(uintptr_t)preloadMessage >> 24;" in load
    assert "temp = (u32)(uintptr_t)scriptMessage >> 24;" in load
    assert "preloadSampleQueue, NULL, OS_MESG_NOBLOCK);" in load
    assert "(OSMesg*)&asyncLoad" in load  # This queue still transports a native pointer.
    acmd = (tree/"include/ultra64/abi.h").read_text()
    assert acmd.count("_a->words.w1 = Port_AudioAddressWord(") == 8
    assert "_a->words.w1 = (uintptr_t)(size);" in acmd  # scalar command, not an address
    flags=["aarch64-linux-gnu-gcc","-std=gnu11","-nostdinc","-fno-builtin","-fno-pie",
           "-I"+str(tree/"include"),"-I"+str(tree/"include/libc"),"-I"+str(root/"port"),
           "-I"+str(root/"port/audio"),"-I"+str(oot),*abi["DEFS"]]
    subprocess.run(flags+["-static","-no-pie",str(root/"tests/native-scene-abi.c"),"-o",str(tree/"scene-test")],check=True)
    subprocess.run(["qemu-aarch64",str(tree/"scene-test")],check=True)
    subprocess.run(["aarch64-linux-gnu-gcc", "-std=c11", "-O2", "-static",
                    "-I"+str(root/"port"), str(root/"tests/native-arena.c"),
                    str(root/"port/native_arena.c"), "-o", str(tree/"arena-fixture")], check=True)
    subprocess.run(["qemu-aarch64", str(tree/"arena-fixture")], check=True, timeout=12)
    subprocess.run(["aarch64-linux-gnu-gcc", "-std=c11", "-O2", "-static",
                    "-I"+str(root/"port"), str(root/"tests/native-asset-span.c"),
                    "-o", str(tree/"asset-span-fixture")], check=True)
    subprocess.run(["qemu-aarch64", str(tree/"asset-span-fixture")], check=True, timeout=12)
    # Generate the REAL retail DMA header from the pinned spec with the
    # donor's host tool, just as its Makefile does. No ROM or fake table.
    spec=tree/"spec.preprocessed"
    with spec.open("w") as out:
        subprocess.run(["cc","-E","-P","-x","c","-I"+str(oot),*abi["DEFS"],
                        str(oot/"spec/spec")],stdout=out,check=True)
    generator=tree/"mkdmadata"
    subprocess.run(["cc","-std=gnu11","-O2","-I"+str(oot/"tools"),
                    *[str(oot/"tools"/name) for name in ("mkdmadata.c","spec.c","util.c")],
                    "-o",str(generator)],check=True)
    subprocess.run([str(generator),str(spec),str(tree/"dmadata_table_spec.h"),
                    str(tree/"compress_ranges.txt")],check=True)
    sys.path.insert(0,str(root/"tools"))
    parser=runpy.run_path(str(root/"tools/oot-arm64-assets.py"))["parse_spec"]
    names=parser(spec.read_text())
    rows=(tree/"dmadata_table_spec.h").read_text().splitlines()
    assert len(rows)>100 and all(line.split("(",1)[1].split(",",1)[0] in names or
                                 line.startswith("DEFINE_DMA_ENTRY(makerom,") for line in rows)
    flags += ["-I"+str(tree)]
    # Compile real patched sources; this catches hook signatures as well as anchors.
    for rel in ("src/audio/internal/thread.c","src/audio/internal/synthesis.c","src/audio/internal/load.c","src/audio/internal/heap.c","src/buffers/audio_heap.c",
                "src/boot/z_std_dma.c","src/dmadata/dmadata.c"):
        subprocess.run(flags+["-O2","-fstack-protector-strong","-Wno-int-to-pointer-cast","-Wno-pointer-to-int-cast",
                         "-c",str(tree/rel),"-o",str(tree/(pathlib.Path(rel).stem+".o"))],check=True)
    subprocess.run([sys.executable, str(root/"tests/arm64-s2dex.py"), str(oot)], check=True)
    # The normal/failure fixture links the actual patched loader with the
    # native POSIX PI worker. Unused game routines have no role in this test.
    load=tree/"pi-load.o"
    fixture=tree/"pi-fixture"
    sections=["-ffunction-sections","-fdata-sections","-O2"]
    subprocess.run(flags+sections+["-Wno-int-to-pointer-cast","-Wno-pointer-to-int-cast",
                   "-c",str(tree/"src/audio/internal/load.c"),"-o",str(load)],check=True)
    subprocess.run(["aarch64-linux-gnu-gcc","-std=gnu11","-fno-pie","-no-pie","-static","-pthread",
                    "-D_LANGUAGE_C","-DTARGET_RGDS_NATIVE_AUDIT","-Wl,--gc-sections",
                    "-I"+str(root/"platform"),"-I"+str(root/"port"),
                    "-idirafter",str(tree/"include"),*sections,
                    *map(str,(root/"tests/native-pi-audio.c",root/"platform/os_hw.c",
                              root/"platform/os_core.c",root/"port/native_dma.c",load)),
                    "-o",str(fixture)],check=True)
    subprocess.run(["qemu-aarch64",str(fixture)],cwd=tree,check=True,timeout=12)
    for mode, reason in (("admission","PI request not admitted"),("completion","accepted PI completion has no room")):
        r=subprocess.run(["qemu-aarch64",str(fixture),mode],cwd=tree,capture_output=True,text=True,timeout=12)
        assert r.returncode in (-signal.SIGABRT,128+signal.SIGABRT) and reason in r.stderr, (mode,r.returncode,r.stderr)
print("Native scene ABI, generated audio/DMA integration and PI completion fixture passed")
