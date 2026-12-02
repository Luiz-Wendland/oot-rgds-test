#!/usr/bin/env python3
"""Compatibility entry point for the shared RGDS64 native library recipe."""
import argparse
from pathlib import Path
import runpy
import subprocess
import sys
HERE=Path(__file__).resolve().parent
COMPILE=runpy.run_path(str(HERE/"oot-arm64-compile.py"))
BUILD=runpy.run_path(str(HERE/"oot-arm64-build.py"))
PIN=COMPILE["LOCAL_RENDERER_PIN"]
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--renderer-source",type=Path,required=True)
    p.add_argument("--donor",type=Path,required=True)
    p.add_argument("--sdk",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--check-only",action="store_true")
    a=p.parse_args()
    renderer=a.renderer_source.resolve()
    BUILD["clean_revision"](renderer,PIN)
    cmd=[sys.executable,str(renderer/"tools/native-library-package.py"),"oot-local",
         str(a.donor.resolve()),str(a.sdk.resolve()),str(a.out.resolve()),"--jobs",str(a.jobs)]
    if a.check_only:cmd.append("--check-only")
    return subprocess.run(cmd,check=False).returncode
if __name__=="__main__":
    try:sys.exit(main())
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        print("Local DSO recipe:",exc,file=sys.stderr);sys.exit(1)
