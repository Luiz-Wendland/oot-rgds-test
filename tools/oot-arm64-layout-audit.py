#!/usr/bin/env python3
"""Compare actual MIPS reference and compiled LP64 object data layouts.

Private metadata only. This is a relocation/size inventory, NOT an
OOTSWP1 generator or an automatic pointer-bearing asset converter.
A same-size record may still have different member layout or semantics.
"""
import argparse
import collections
import hashlib
import json
import os
import sys
from pathlib import Path
from elfmini import Elf, SHF_ALLOC, SHF_EXEC


def inventory(elf):
    out = collections.defaultdict(list)
    relocations = {}
    for name, value, size, kind, binding, section in elf.symbols():
        if kind != 1 or not size or not 0 < section < len(elf.sections):
            continue
        s = elf.sections[section]
        if not s.flags & SHF_ALLOC or s.flags & SHF_EXEC or s.name == ".oot_gfx_fixups":
            continue
        # Inputs are relocatable object files; st_value is section-relative.
        if value+size > s.size:
            raise ValueError(f"symbol outside section: {name}")
        if section not in relocations:
            relocations[section] = elf.relocs_for(s)
        rels = sorted(r-value for r in relocations[section] if value <= r < value+size)
        out[name].append({"size": size, "section": s.name, "relocations": rels})
    return out


def compare(ref, native):
    rows = []
    for name in sorted(set(ref) | set(native)):
        a, b = ref.get(name, []), native.get(name, [])
        if len(a) != 1 or len(b) != 1:
            status = "missing_or_ambiguous"
        elif a[0]["size"] != b[0]["size"]:
            status = "size_changed"
        elif a[0]["relocations"] != b[0]["relocations"]:
            status = "relocations_changed"
        else:
            status = "same_size_and_relocation_offsets_unverified"
        rows.append({"symbol":name,"status":status,"mips":a,"aarch64":b})
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("oot",type=Path)
    p.add_argument("compiled",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    os.umask(0o077)
    oot,compiled,out=a.oot.resolve(),a.compiled.resolve(),a.out.resolve()
    report=json.loads((compiled/"compile-report.json").read_text())
    if report["scope"] not in ("assets","game","all"):
        p.error("need real asset or game compile inventory")
    build=oot/"build/ntsc-1.1"
    if not build.is_dir():
        p.error("missing matching MIPS reference build")
    if out.exists() or any(out==q or out.is_relative_to(q) for q in (oot,compiled)):
        p.error("new private report directory outside inputs required")
    out.mkdir(parents=True)
    entries=[]
    counts=collections.Counter()
    for item in report["results"]:
        kind=item["kind"]
        if kind not in ("game","assets"):
            continue
        rel=Path(item["source"]).with_suffix(".o")
        r=(build/rel).resolve()
        if not r.is_relative_to(build.resolve()):
            raise ValueError("invalid reference path")
        entry={"source":item["source"],"kind":kind}
        if not item["ok"]:
            entry["status"]="native_compile_failed"
        elif not r.is_file():
            entry["status"]="reference_missing"
        else:
            n=(compiled/item["object"]).resolve()
            if not n.is_relative_to(compiled) or hashlib.sha256(n.read_bytes()).hexdigest()!=item["sha256"]:
                raise ValueError("native object changed")
            re,ne=Elf(r),Elf(n)
            if re.bits!=32 or re.e!=">" or int.from_bytes(re.data[18:20],"big")!=8:
                raise ValueError(f"not reference MIPS: {rel}")
            if ne.bits!=64 or ne.e!="<" or int.from_bytes(ne.data[18:20],"little")!=183:
                raise ValueError(f"not AArch64: {rel}")
            rows=compare(inventory(re),inventory(ne))
            for row in rows:counts[row["status"]]+=1
            entry.update(status="audited",static_gfx_fixups=item.get("static_fixups",0),symbols=rows)
        counts[entry["status"]]+=1
        entries.append(entry)
    data={"decomp":report["decomp"],"port":report["port"],"scope":report["scope"],
          "counts":dict(counts),"objects":entries,"asset_conversion_certified":False,
          "remaining":["wire-to-host typed scene/actor/animation/collision records",
                       "asset relocation identities and pointer graphs",
                       "audio allocator/cache/DMA ownership","native runtime boot"]}
    (out/"layout-audit.json").write_text(json.dumps(data,indent=2)+"\n")
    print(json.dumps(data["counts"],indent=2))
    print("Same-size symbols are NOT certified; do not reuse the ARM32 swapmap.")
    return 0


if __name__=="__main__":
    sys.exit(main())
