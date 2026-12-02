#!/usr/bin/env python3
"""Build ONLY the private native graphics DSO using the proven BananaOS SDK."""
import argparse
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

from native_local import SONAME, digest, package_library
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
COMPILE=runpy.run_path(str(HERE/"oot-arm64-compile.py"))
BUILD=runpy.run_path(str(HERE/"oot-arm64-build.py"))
PIN=COMPILE["LOCAL_RENDERER_PIN"]
DONOR_PIN="2a7f3799fc56d76db6587f0770b2585de25bf8a5"

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--renderer-source",type=Path,required=True)
    p.add_argument("--donor",type=Path,required=True,help="pinned oot-miyoomini renderer donor")
    p.add_argument("--sdk",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--check-only",action="store_true")
    a=p.parse_args()
    renderer,donor,sdk,out=(x.resolve() for x in (a.renderer_source,a.donor,a.sdk,a.out))
    if not 1<=a.jobs<=32:
        p.error("--jobs must be 1..32")
    if out.exists() or any(out==x or out.is_relative_to(x) or x.is_relative_to(out)
                           for x in (ROOT,renderer,donor,sdk)):
        p.error("new output directory must be isolated")
    BUILD["clean_revision"](renderer,PIN)
    BUILD["clean_revision"](donor,DONOR_PIN)
    BUILD["sdk_tools"](sdk)
    for name in ("cmake","ninja"):
        if not shutil.which(name):
            p.error("missing host tool "+name)
    print("Pinned renderer, donor and BananaOS SDK preflight passed.",flush=True)
    if a.check_only:
        return 0
    os.umask(0o077)
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    build=out/"build"
    subprocess.run(["cmake","-S",str(renderer),"-B",str(build),"-G","Ninja",
                    "-DCMAKE_BUILD_TYPE=Release",
                    "-DCMAKE_TOOLCHAIN_FILE="+str(sdk/"toolchain.cmake"),
                    "-DRG64_OOT_SOURCE="+str(donor),"-DRG64_BUILD_SDL2=ON"],check=True)
    subprocess.run(["cmake","--build",str(build),"--target","rgds64-oot-local-shared",
                    "--parallel",str(a.jobs)],check=True)
    library=build/SONAME
    if not library.is_file():
        raise ValueError("expected native renderer SONAME missing from build")
    package=out/"package";package.mkdir(mode=0o700)
    shutil.copyfile(library,package/SONAME)
    (package/SONAME).chmod(0o600)
    shutil.copyfile(sdk/"provenance.txt",package/"provenance.txt")
    (package/"renderer-commit.txt").write_text(PIN+"\n")
    (package/"SHA256SUMS").write_text(digest(package/SONAME)+"  "+SONAME+"\n")
    package_library(package,PIN)
    print("Verified local BananaOS DSO package:",package)
    print("Pass this directory to oot-arm64-build.py --local-package.")
    return 0

if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        print(f"Local DSO build: {exc}",file=sys.stderr)
        sys.exit(1)
