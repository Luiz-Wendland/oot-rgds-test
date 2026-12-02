#!/usr/bin/env python3
"""Stage a reviewed private ARM64 first-boot candidate, never an existing install."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from elfmini import Elf
from native_local import SONAME, package_library, require_local_executable
import subprocess

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def executable(p):
    e=Elf(p)
    if e.bits!=64 or e.e!="<" or int.from_bytes(e.data[18:20],"little")!=183 or int.from_bytes(e.data[16:18],"little") not in (2,3):
        raise ValueError(f"not an AArch64 executable: {p.name}")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("linked",type=Path)
    p.add_argument("assets",type=Path)
    p.add_argument("worker",type=Path,nargs="?")
    p.add_argument("dest",type=Path)
    p.add_argument("--local-package",type=Path)
    p.add_argument("--platform-source",type=Path)
    p.add_argument("--audio",type=Path,required=True,help="native audio bridge from the local compatible build")
    a=p.parse_args()
    os.umask(0o077)
    linked,assets,dest,audio=(x.resolve() for x in (a.linked,a.assets,a.dest,a.audio))
    worker=a.worker.resolve() if a.worker else None
    package=a.local_package.resolve() if a.local_package else None
    platform=a.platform_source.resolve() if a.platform_source else None
    if not re.fullmatch(r"ZeldaOoT-ZC-ARM64-.+",dest.name):
        p.error("choose a new ZeldaOoT-ZC-ARM64-* directory")
    if any(dest==x or dest.is_relative_to(x) or x.is_relative_to(dest) for x in (linked,assets,audio,*[p for p in (worker,package,platform) if p])):
        p.error("stage must not overlap source inputs")
    r=json.loads((linked/"link-report.json").read_text())
    pack=json.loads((assets/"asset-report.json").read_text())
    elf=linked/"native-link-probe.elf";cart=assets/"oot64.cart"
    if (not r.get("first_boot_eligible") or not r.get("link_layout_verified") or
        not pack["coverage_complete"] or pack["unresolved"] or not r["native_cart_id"] or
        r["native_cart_id"]!=pack["cart_id"] or r["port"]!=pack["port"] or
        r["asset_report_sha256"]!=digest(assets/"asset-report.json") or
        r["cart_sha256"]!=digest(cart) or r["elf_sha256"]!=digest(elf)):
        p.error("incomplete/mismatched private link or assets")
    local=r["profile"]=="banana-local"
    executable(elf);executable(audio)
    files=[(elf,"oot-zc",0o700),(cart,"oot64.cart",0o600),(audio,"rgds-audio-bridge",0o700)]
    here=Path(__file__).resolve().parent
    if local:
        if worker or not package or not platform or not r.get("local_loader_verified"):
            p.error("local stage needs matching package and platform, no graphics worker")
        library=package_library(package,r["renderer"])
        if digest(library)!=r["local_library_sha256"]:
            p.error("local library differs from the one used by the linker")
        require_local_executable(elf)
        def git(*args):
            return subprocess.check_output(["git","-C",str(platform),*args],text=True).strip()
        panels=platform/"ports/common/rgds-panels.sh"
        if git("rev-parse","HEAD")!=r["native_platform"] or git("status","--porcelain","--","ports/common/rgds-panels.sh"):
            p.error("local companion-panel helper is not from the pinned platform")
        files += [(library,SONAME,0o600),(panels,"rgds-panels.sh",0o600)]
        script=(here/"oot-arm64-local-launch.sh").read_text()
    else:
        if not worker or package or platform or r["profile"]!="banana-zc":
            p.error("worker stage requires the matching v4 graphics worker")
        executable(worker)
        wdir=worker.parent
        if (wdir/"renderer-commit.txt").read_text().strip()!=r["renderer"]:
            p.error("wrong renderer revision")
        expected=[line.split()[0] for line in (wdir/"SHA256SUMS").read_text().splitlines()
                  if len(line.split())==2 and line.split()[1]=="rgds64-oot-zc"]
        if expected!=[digest(worker)]:p.error("worker checksum mismatch")
        files.append((worker,"rgds64-oot-zc",0o700))
        script=(here/"oot-zc-stage.sh").read_text().split("<<'LAUNCH'\n",1)[1].split("\nLAUNCH\n",1)[0]
        old='exec ./oot-zc "$@"'
        if script.count(old)!=1:raise ValueError("launcher anchor changed")
        script=script.replace(old,'export RG64_ZC_DISABLE_FI=1 RGDS_ZC_SHARE_STATICS=0\nexec ./oot-zc --native-first-boot "$@"')
    dest.mkdir(mode=0o700,parents=False,exist_ok=False)
    for src,name,mode in files:
        shutil.copyfile(src,dest/name);(dest/name).chmod(mode)
    (dest/"saves-zc").mkdir(mode=0o700)
    (dest/".rgds64-zc-session").write_text("RGDS64-ZC-EXPERIMENT-1\n")
    (dest/"launch-zc.sh").write_text(script+"\n");(dest/"launch-zc.sh").chmod(0o700)
    (dest/"native-provenance.json").write_text(json.dumps({"port":r["port"],"renderer":r["renderer"],
        "native_platform":r.get("native_platform"),"profile":r["profile"],"cart_id":r["native_cart_id"],
        "sha256":{n:digest(dest/n) for _,n,_ in files},
        "booted":False},indent=2)+"\n")
    print("Private AArch64 test staged. First run only from the new isolated directory.")

if __name__=="__main__":main()
