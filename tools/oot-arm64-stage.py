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
    p.add_argument("worker",type=Path)
    p.add_argument("dest",type=Path)
    p.add_argument("--audio",type=Path,required=True,help="native audio bridge from the local compatible build")
    a=p.parse_args()
    os.umask(0o077)
    linked,assets,worker,dest,audio=(x.resolve() for x in (a.linked,a.assets,a.worker,a.dest,a.audio))
    if not re.fullmatch(r"ZeldaOoT-ZC-ARM64-.+",dest.name):
        p.error("choose a new ZeldaOoT-ZC-ARM64-* directory")
    if any(dest==x or dest.is_relative_to(x) or x.is_relative_to(dest) for x in (linked,assets,worker,audio)):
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
    for f in (elf,worker,audio):executable(f)
    wdir=worker.parent
    if (wdir/"renderer-commit.txt").read_text().strip()!=r["renderer"]:
        p.error("wrong renderer revision")
    expected=[line.split()[0] for line in (wdir/"SHA256SUMS").read_text().splitlines()
              if len(line.split())==2 and line.split()[1]=="rgds64-oot-zc"]
    if expected!=[digest(worker)]:p.error("worker checksum mismatch")
    script=(Path(__file__).resolve().parent/"oot-zc-stage.sh").read_text().split("<<'LAUNCH'\n",1)[1].split("\nLAUNCH\n",1)[0]
    old='exec ./oot-zc "$@"'
    if script.count(old)!=1:raise ValueError("launcher anchor changed")
    script=script.replace(old,'export RG64_ZC_DISABLE_FI=1 RGDS_ZC_SHARE_STATICS=0\nexec ./oot-zc --native-first-boot "$@"')
    dest.mkdir(mode=0o700,parents=False,exist_ok=False)
    for src,name,mode in ((elf,"oot-zc",0o700),(cart,"oot64.cart",0o600),(worker,"rgds64-oot-zc",0o700),
                          (audio,"rgds-audio-bridge",0o700)):
        shutil.copyfile(src,dest/name);(dest/name).chmod(mode)
    (dest/"saves-zc").mkdir(mode=0o700)
    (dest/".rgds64-zc-session").write_text("RGDS64-ZC-EXPERIMENT-1\n")
    (dest/"launch-zc.sh").write_text(script+"\n");(dest/"launch-zc.sh").chmod(0o700)
    (dest/"native-provenance.json").write_text(json.dumps({"port":r["port"],"renderer":r["renderer"],
        "native_platform":r.get("native_platform"),"cart_id":r["native_cart_id"],"sha256":{n:digest(dest/n) for n in ("oot-zc","oot64.cart","rgds64-oot-zc","rgds-audio-bridge")},
        "booted":False},indent=2)+"\n")
    print("Private AArch64 test staged. First run only from the new isolated directory.")

if __name__=="__main__":main()
