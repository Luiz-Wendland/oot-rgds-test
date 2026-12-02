#!/usr/bin/env python3
"""Run the actual game-facing hooks with a real RGDS64 DSO, without ROM."""
import argparse
import os
from pathlib import Path
import runpy
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from native_local import require_local_executable, SONAME, dynamic_relocations
from native_memory import inspect
fix=runpy.run_path(str(ROOT/"tools/oot-arm64-fixups.py"))

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("renderer",type=Path)
    p.add_argument("library",type=Path)
    p.add_argument("out",type=Path)
    a=p.parse_args()
    renderer,library,out=(x.resolve() for x in (a.renderer,a.library,a.out))
    out.mkdir(parents=True,exist_ok=False)
    raw=out/"local-hooks.raw"
    exe=out/"local-hooks"
    flags=["gcc","-std=gnu11","-O2","-g","-fno-pie","-no-pie","-Wl,-z,now",
           "-Wl,-Ttext-segment=0x80400000","-Wl,-T,"+str(ROOT/"tools/oot-zc-sections.ld"),
           "-Wl,--export-dynamic","-DTARGET_RGDS","-DTARGET_RGDS_ZC",
           "-DTARGET_RGDS_LOCAL","-DTARGET_RGDS_NATIVE_AUDIT",
           "-I"+str(ROOT/"port"),"-I"+str(ROOT/"platform"),"-I"+str(renderer/"include")]
    sources=[ROOT/"tests/native-local-hooks.c",ROOT/"port/rgds/zero_copy.c",
             ROOT/"port/frame_interp.c",renderer/"adapters/oot/zc_local_client.c"]
    subprocess.run([*flags,*map(str,sources),str(library),"-lm","-pthread","-o",str(raw)],check=True)
    require_local_executable(raw)
    report=inspect(raw,allow_local=True)
    assert report["fits"],report
    assert fix["patch_elf"](raw,exe,allow_local=True)==1
    # The worker profile must still reject a dynamically linked ELF.
    try:
        fix["patch_elf"](raw,out/"unexpected")
    except ValueError as exc:
        assert "static executable" in str(exc)
    else:
        raise AssertionError("worker profile accepted local dynamic link")
    exe.chmod(0o700)
    env=dict(os.environ,LD_LIBRARY_PATH=str(library.parent),LD_BIND_NOW="1",
             EGL_PLATFORM="surfaceless",LIBGL_ALWAYS_SOFTWARE="1",LP_NUM_THREADS="2")
    subprocess.run([str(exe)],env=env,check=True,timeout=60)
    print("Native linked-hook integration and dynamic ELF guards passed")

if __name__=="__main__":
    main()
