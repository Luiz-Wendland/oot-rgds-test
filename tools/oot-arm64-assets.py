#!/usr/bin/env python3
"""Build private LP64 asset segments and a matching cartridge.

The reference spec supplies exact object membership/order. Native object
files supply data layouts; the AArch64 linker resolves their relocations.
Each segment keeps its original segmented address base. A second link
resolves cross-segment and relocated VROM symbols. No ROM/asset output
belongs in git or public CI. Incomplete coverage produces a probe, never
a boot-certified cart.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import struct
import subprocess
import sys
import zlib
from concurrent.futures import ThreadPoolExecutor
from elfmini import Elf, SHF_ALLOC, SHF_EXEC, SHT_PROGBITS, SHN_ABS
from oot_build_gates import SCHEMA as BUILD_SCHEMA, source_state, validated_objects
from oot_object_reuse import toolchain_identity
import oot_native_wire as clean_wire
import shutil

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
abi=runpy.run_path(str(HERE/"arm64-abi-check.py"))
TRAILER=struct.Struct("<16sIIII")
MAGIC=b"OOT64-CART-v1"
LIMIT=0x10000000
# PI cart window ends at 0x1fc00000, not 0x20000000.
CART_LIMIT=0x0fc00000
RUNTIME_ASSET_SYMBOLS = {"gIdentityMtx"}
NAME=re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def align(n,a=16):
    return (n+a-1)&~(a-1)

def parse_spec(text):
    out={}
    current=None
    for raw in text.splitlines():
        line=raw.strip()
        if line=="beginseg":
            if current is not None:
                raise ValueError("nested spec segment")
            current={"name":None,"members":[]}
        elif line=="endseg":
            if current is None or not current["name"] or current["name"] in out:
                raise ValueError("invalid or duplicate spec segment")
            out[current["name"]]=current["members"]
            current=None
        elif current is not None:
            m=re.fullmatch(r'name\s+"([^"]+)"',line)
            if m:
                if not NAME.fullmatch(m[1]) or current["name"] is not None:
                    raise ValueError("invalid spec name")
                current["name"]=m[1]
            m=re.fullmatch(r'include\s+"(\*?)\$\(BUILD_DIR\)/([^"]+)"',line)
            if m:
                path=Path(m[2])
                if path.is_absolute() or ".." in path.parts or path.suffix!=".o":
                    raise ValueError("invalid spec object")
                current["members"].append(path.as_posix())
            elif line.startswith("include "):
                raise ValueError(f"unsupported spec include: {line}")
    if current is not None or not out:
        raise ValueError("incomplete spec")
    return out

def symbol_map(e):
    out={}
    for name,value,size,kind,binding,sec in e.symbols():
        if binding not in (1,2) or kind not in (0,1) or not NAME.fullmatch(name):
            continue
        if sec==0 or value>=LIMIT:
            continue
        if sec!=SHN_ABS and not (0<sec<len(e.sections) and e.sections[sec].name.startswith("..")):
            continue
        if name in out and out[name]!=value:
            raise ValueError(f"ambiguous reference symbol: {name}")
        out[name]=value
    return out

def object_info(path):
    e=Elf(path)
    if e.bits!=64 or e.e!="<" or struct.unpack_from("<HH",e.data,16)!=(1,183):
        raise ValueError(f"not relocatable AArch64: {path.name}")
    for s in e.sections:
        if not s.size or not s.flags&SHF_ALLOC:
            continue
        if s.flags&SHF_EXEC or s.type!=SHT_PROGBITS or not (
            s.name==".oot_gfx_fixups" or s.name.startswith((".data",".rodata",".sdata"))):
            raise ValueError(f"unsupported allocated asset section: {path.name}:{s.name}")
    defined={n for n,v,z,k,b,s in e.symbols() if b in (1,2) and s!=0}
    required={n for n,v,z,k,b,s in e.symbols() if b in (1,2) and s==0}
    return defined,required

def link_segment(name,base,objects,externals,work,ld,phase):
    # One ELF per segment avoids overlapping VMAs of N64 objects/rooms.
    defined=set()
    required=set()
    for path in objects:
        d,r=object_info(path)
        if defined&d:
            raise ValueError(f"{name}: duplicate native definition {sorted(defined&d)[:3]}")
        defined|=d
        required|=r
    need=required-defined
    missing=need-externals.keys()
    if missing:
        raise ValueError(f"{name}: unresolved asset symbols {sorted(missing)[:8]}")
    if any(not NAME.fullmatch(n) or not (
        0 <= externals[n] < LIMIT or
        n in RUNTIME_ASSET_SYMBOLS and 0x80400000 <= externals[n] < 0x81000000
    ) for n in need):
        raise ValueError(f"{name}: invalid external asset address")
    script=work/f"{name}.{phase}.ld"
    output=work/f"{name}.{phase}.elf"
    log=work/f"{name}.{phase}.log"
    lines=["OUTPUT_ARCH(aarch64)"]
    lines += [f"{n} = 0x{externals[n]:x};" for n in sorted(need)]
    lines += ["SECTIONS {",f"  .asset 0x{base:x} : {{",
              "    *(.data .data.* .rodata .rodata.* .sdata .sdata.*)",
              "    . = ALIGN(16);", "  }",
              "  .oot_asset_fixups ALIGN(8) : { *(.oot_gfx_fixups) }",
              "  /DISCARD/ : { *(.comment .note* .debug* .gnu.attributes .eh_frame*) }",
              "}"]
    script.write_text("\n".join(lines)+"\n")
    response=work/f"{name}.{phase}.rsp"
    response.write_text("\n".join(shlex.quote(str(p)) for p in objects)+"\n")
    cmd=ld+["--build-id=none","-N","--no-undefined","-T",str(script),
            "-o",str(output),"@"+str(response)]
    p=subprocess.run(cmd,capture_output=True,text=True,errors="replace")
    log.write_text(shlex.join(cmd)+"\n"+p.stdout+p.stderr)
    if p.returncode:
        raise ValueError(f"{name}: asset link failed; see {log.name}")
    e=Elf(output)
    if e.bits!=64 or e.e!="<" or struct.unpack_from("<HH",e.data,16)!=(2,183):
        raise ValueError(f"{name}: invalid linked asset ELF")
    secs=[s for s in e.sections if s.name==".asset"]
    if len(secs)!=1 or secs[0].addr!=base or not secs[0].size or secs[0].type!=SHT_PROGBITS:
        raise ValueError(f"{name}: missing native asset segment")
    sec=secs[0]
    if sec.size>0x1000000 or (base&0xffffff)+sec.size>0x1000000:
        raise ValueError(f"{name}: segment exceeds 24-bit offset range")
    for s in e.sections:
        if s.size and s.flags&SHF_ALLOC and s.name not in (".asset",".oot_asset_fixups"):
            raise ValueError(f"{name}: unexpected output section {s.name}")
    symbols={n:v for n,v,z,k,b,s in e.symbols()
             if b in (1,2) and s==sec.idx and k in (0,1) and NAME.fullmatch(n)}
    if any(not base<=v<=base+sec.size for v in symbols.values()):
        raise ValueError(f"{name}: out-of-segment native symbol")
    data=bytearray(e.section_bytes(sec))
    seen=set()
    for f in (s for s in e.sections if s.name==".oot_asset_fixups"):
        if f.size%16:
            raise ValueError(f"{name}: malformed Gfx fixups")
        for site,value in struct.iter_unpack("<QQ",e.section_bytes(f)):
            off=site-base
            if off<0 or off+4>len(data) or off%8!=4 or off in seen or value>0xffffffff or data[off:off+4]!=b"\0"*4:
                raise ValueError(f"{name}: invalid Gfx fixup")
            struct.pack_into("<I",data,off,value)
            seen.add(off)
    return bytes(data),symbols,len(seen)

def read_cart(path,dma_start,dma_end):
    raw=path.read_bytes()
    if len(raw)<64 or len(raw)>CART_LIMIT or raw[:4]!=b"\x80\x37\x12\x40" or raw[0x3c:0x40]!=b"ZLE\x01":
        raise ValueError("expected private USA 1.1 z64-derived cart")
    magic,version,total,mapid,_=TRAILER.unpack_from(raw,len(raw)-32)
    if magic.rstrip(b"\0")!=b"OOTMIYOO-CART" or version!=2 or total!=len(raw) or not mapid:
        raise ValueError("expected original ARM32 cart format v2")
    data=bytearray(raw[:-32])
    if not 0<dma_start<dma_end<=len(data) or (dma_end-dma_start)%16:
        raise ValueError("reference DMA range invalid")
    rows=[]
    for off in range(dma_start,dma_end,16):
        vs,ve,rs,re=struct.unpack_from("<IIII",data,off)
        if not ve:
            if vs or rs or re:
                raise ValueError("invalid DMA terminator")
            return data,rows
        if ve<vs or (rs!=0xffffffff and (re or rs+ve-vs>len(data))) or (rs==0xffffffff and re!=0xffffffff):
            raise ValueError("invalid or compressed ARM32 cart entry")
        rows.append((off,vs,ve,rs,re))
    raise ValueError("missing DMA terminator")

def assign_ranges(rows,sizes):
    """Keep original VROM for equal-size segments; move expanded segments."""
    last=align(max(x[2] for x in rows))
    occupied={}
    for name,(vs,ve,n) in sorted(sizes.items()):
        if not vs<ve or n<=0 or n%16:
            raise ValueError(f"{name}: invalid segment range/size")
        if n==ve-vs:
            a,b=vs,ve
        else:
            a,b=last,last+n
            last=align(b)
        if b>=LIMIT:
            raise ValueError("native VROM range exhausted")
        occupied[name]=(a,b)
    return occupied

def rewrite_cart(data,rows,replacements):
    """Replace complete DMA files, never mutate a partial original segment."""
    by_range={}
    for off,vs,ve,rs,re in rows:
        if vs<ve:
            if (vs,ve) in by_range:
                raise ValueError("duplicate nonempty reference DMA range")
            by_range[vs,ve]=(off,rs,re)
    seen=set()
    for old,new,blob in replacements:
        if old not in by_range or old in seen or new[1]-new[0]!=len(blob):
            raise ValueError("invalid native replacement")
        off,rs,re=by_range[old]
        if rs==0xffffffff:
            raise ValueError("cannot replace absent ROM segment")
        pos=align(len(data))
        if align(pos+len(blob),4096)+32>CART_LIMIT:
            raise ValueError("native cart exceeds supported size")
        data.extend(b"\0"*(pos-len(data)))
        data.extend(blob)
        struct.pack_into("<IIII",data,off,*new,pos,0)
        seen.add(old)
    # Validate final table ranges, not just generated replacements.
    ranges=[]
    for off,*_ in rows:
        vs,ve,rs,re=struct.unpack_from("<IIII",data,off)
        if vs<ve:
            ranges.append((vs,ve))
    ranges.sort()
    if any(a[1]>b[0] for a,b in zip(ranges,ranges[1:])):
        raise ValueError("overlapping native VROM files")
    if align(len(data),4096)+32>CART_LIMIT:
        raise ValueError("native cart exceeds physical PI window")
    data.extend(b"\0"*(align(len(data),4096)-len(data)))
    crc=zlib.crc32(data)&0xffffffff
    if not crc:
        raise ValueError("reserved zero native cart ID")
    data.extend(TRAILER.pack(MAGIC,1,len(data)+32,crc,0))
    return crc

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("oot",type=Path)
    p.add_argument("compiled",type=Path,help="full successful --scope assets report")
    p.add_argument("--base-cart",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--review",type=Path,help="JSON maps retain/relayout to explicit review reasons")
    p.add_argument("--native-clean", action="store_true")
    p.add_argument("--reuse-cart", type=Path, help="reuse an identical verified private cart")
    p.add_argument("--runtime-probe",type=Path,required=True,
                   help="private ARM64 link/layout probe directory")
    p.add_argument("--cc",default="aarch64-linux-gnu-gcc")
    p.add_argument("--ld",default="aarch64-linux-gnu-ld")
    p.add_argument("--jobs",type=int,default=6)
    a=p.parse_args()
    if not 1<=a.jobs<=32:
        p.error("--jobs must be 1..32")
    os.umask(0o077)
    oot,compiled,out=a.oot.resolve(),a.compiled.resolve(),a.out.resolve()
    if any(out==q or out.is_relative_to(q) or q.is_relative_to(out) for q in (oot,compiled,ROOT)):
        p.error("new private output outside all source/build trees")
    port=subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip()
    rev=abi["revision"](oot)
    report=json.loads((compiled/"compile-report.json").read_text())
    if (report.get("scope")!="assets" or report.get("asset_limit")!=0 or report.get("port")!=port or
        report.get("decomp")!=rev or report.get("failures") or not report.get("static_fixup_lowering") or
        not report.get("total") or report["compiled"]!=report["total"] or len(report["results"])!=report["total"]):
        p.error("full successful native asset compile from this revision required")
    cc,ld=shlex.split(a.cc),shlex.split(a.ld)
    abi["compiler"](cc)
    source_states = {"port": source_state(ROOT), "decomp": source_state(oot)}
    current_toolchain = toolchain_identity(cc)
    toolchain = report.get("build_inputs", {}).get("compiler")
    if (report.get("build_inputs_schema") != BUILD_SCHEMA or not toolchain or
        toolchain != current_toolchain or report["build_inputs"]["sources"] != source_states):
        p.error("asset compile provenance differs; regenerate using verified object reuse")
    objects, fixcounts = {}, {}
    for item, obj in validated_objects(compiled, report):
        if item["kind"] != "assets":
            p.error("asset report contains a non-asset object")
        rel = Path(item["source"]).with_suffix(".o").as_posix()
        objects[rel] = obj
        fixcounts[rel] = item["static_fixups"]
    out.mkdir(parents=True,exist_ok=False)
    work=out/"link"
    work.mkdir()
    spec=subprocess.check_output(cc+abi["DEFS"]+["-E","-P","-x","c","-I"+str(oot),str(oot/"spec/spec")],text=True)
    spec=parse_spec(spec)
    if a.native_clean:
        clean_wire.validate_spec(spec)
    mips=Elf(oot/"build/ntsc-1.1/oot-ntsc-1.1.elf")
    if mips.bits!=32 or mips.e!=">" or struct.unpack_from(">H",mips.data,18)[0]!=8:
        raise ValueError("expected matching MIPS reference ELF")
    ref=symbol_map(mips)
    probe = a.runtime_probe.resolve()
    probe_report = json.loads((probe/"link-report.json").read_text())
    probe_elf = probe/"native-link-probe.elf"
    if (probe_report["port"] != port or probe_report["decomp"] != rev or
        not probe_report.get("link_layout_verified") or
        digest(probe_elf) != probe_report["elf_sha256"]):
        p.error("verified runtime layout probe from this revision required")
    runtime_symbols = {
        n: v for n,v,z,k,b,s in Elf(probe_elf).symbols()
        if n in RUNTIME_ASSET_SYMBOLS and b == 1 and k == 1 and s != 0 and z
    }
    if runtime_symbols.keys() != RUNTIME_ASSET_SYMBOLS:
        p.error("runtime layout probe is missing required asset symbols")
    ref.update(runtime_symbols)
    # Linker-defined segment symbols may be NOTYPE and not assigned to a
    # data section. Admit only these exact, bounded ROM/segment names.
    for name,value,*_ in mips.symbols():
        if re.fullmatch(r"_[A-Za-z0-9_]+Segment(?:Rom)?(?:Start|End)",name) and value<LIMIT:
            if name in ref and ref[name]!=value:
                raise ValueError(f"ambiguous reference linker symbol {name}")
            ref[name]=value
    data,rows=read_cart(a.base_cart,ref["_dmadataSegmentRomStart"],ref["_dmadataSegmentRomEnd"])
    original_ranges={(x[1],x[2]) for x in rows if x[1]<x[2]}
    sections={s.name[2:]:s for s in mips.sections if s.name.startswith("..") and s.type==SHT_PROGBITS}
    review=json.loads(a.review.read_text()) if a.review else {}
    for k in ("retain","relayout"):
        if not isinstance(review.get(k,{}),dict) or any(not isinstance(v,str) or not v.strip() for v in review.get(k,{}).values()):
            p.error("review must provide nonempty reasons per segment")
    retain=review.get("retain",{});relayout=review.get("relayout",{})
    candidates={}
    unresolved={}
    covered=set()
    retained={}
    wire_verified={}
    if a.native_clean and (set(retain) & (set(clean_wire.HINTS) | set(clean_wire.DEFERRED))):
        raise ValueError("native-clean wire classifications cannot be overridden by --review")
    for name,members in spec.items():
        have=[m for m in members if m in objects]
        start,end=ref.get(f"_{name}SegmentRomStart"),ref.get(f"_{name}SegmentRomEnd")
        if (start,end) not in original_ranges:
            if have:
                unresolved[name]="native members without a nonempty DMA range"
            continue
        if have:
            covered.update(have)
            if len(have)!=len(members) or name not in sections:
                unresolved[name]="partial source coverage or missing reference segment"
                continue
            candidates[name]=(sections[name].addr,start,end,have)
        elif a.native_clean and name in clean_wire.HINTS:
            wire_verified[name]=clean_wire.verify_hint(name,oot,mips,sections.get(name),rows,data,start,end)
            retained[name]="verified unchanged byte-only QuestHintCmd stream"
        elif name in retain:
            retained[name]=retain[name]
        elif name in ("makerom","boot","dmadata","code","Audiobank","Audioseq","Audiotable") or name.startswith("ovl_"):
            retained[name]="original wire data / statically linked overlay; not a native asset graph"
        else:
            unresolved[name]="no native source; explicit wire-layout review required"
    for rel in sorted(objects.keys()-covered):
        unresolved[rel]="native asset object not accounted for by reference spec"
    if not candidates:
        raise ValueError("no complete native asset segment")
    if a.native_clean:
        if set(wire_verified) != set(clean_wire.HINTS):
            raise ValueError("missing native-clean byte-wire proof")
        clean_wire.validate_pending(unresolved)
    linker=Path(shutil.which(ld[0]) or ld[0]).resolve(strict=True)
    pack_inputs=clean_wire.identity({
        "schema":1,"decomp":rev,"reference":digest(oot/"build/ntsc-1.1/oot-ntsc-1.1.elf"),
        "spec":spec,"base_cart":digest(a.base_cart),"runtime_symbols":runtime_symbols,
        "compiler":current_toolchain,"linker":[str(linker),digest(linker),ld[1:]],
        "tools":{n:digest(HERE/n) for n in ("oot-arm64-assets.py","oot_native_wire.py","elfmini.py")},
        "objects":{n:[digest(p),fixcounts[n]] for n,p in sorted(objects.items())},
        "review":review,"native_clean":a.native_clean,"wire_verified":wire_verified,
        "retained":retained,"pending":unresolved,"missing":report.get("asset_source_missing",[])})
    current={"port":port,"decomp":rev,"source_states":source_states,
             "compiler_identity":current_toolchain,"runtime_symbols":runtime_symbols,
             "base_cart_sha256":digest(a.base_cart)}
    cached=clean_wire.reuse_pack(a.reuse_cart,out,pack_inputs,candidates,retained,wire_verified,unresolved,
                                 current,runpy.run_path(str(HERE/"oot-arm64-stage.py"))["verify_cart"],digest)
    if cached is not None:
        if source_states != {"port":source_state(ROOT),"decomp":source_state(oot)}:
            raise ValueError("source checkouts changed during cart reuse")
        print("Reused identical verified cart and runtime matrix binding")
        return 0 if cached["coverage_complete"] else 2
    def one(name,phase,external):
        base,vs,ve,members=candidates[name]
        blob,syms,count=link_segment(name,base,[objects[m] for m in members],external,work,ld,phase)
        if count!=sum(fixcounts[m] for m in members):
            raise ValueError(f"{name}: Gfx fixup inventory mismatch")
        return name,blob,syms
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        first=dict((n,(b,s)) for n,b,s in pool.map(lambda n:one(n,1,ref),candidates))
    sizes={n:(candidates[n][1],candidates[n][2],len(b)) for n,(b,s) in first.items()}
    ranges=assign_ranges(rows,sizes)
    external=dict(ref)
    native_symbols={}
    layout_deltas={}
    for name,(blob,syms) in first.items():
        base,vs,ve,_=candidates[name]
        # Never leave an old segmented symbol in a repacked segment.
        expected={n for n,v,z,k,b,s in mips.symbols() if b==1 and k==1 and
                  s==sections[name].idx and z and NAME.fullmatch(n)}
        if expected-syms.keys():
            unresolved[name]="missing native exported symbols: "+", ".join(sorted(expected-syms.keys())[:8])
        for n in expected:
            external.pop(n,None)
        if native_symbols.keys()&syms.keys():
            raise ValueError(f"{name}: duplicate global native asset symbol")
        native_symbols.update(syms)
        external.update(syms)
        rstart,rend=ranges[name]
        changes={f"_{name}SegmentRomStart":rstart,f"_{name}SegmentRomEnd":rend,
                 f"_{name}SegmentStart":base,f"_{name}SegmentEnd":base+len(blob)}
        native_symbols.update(changes);external.update(changes)
        moved_symbols={n:{"old":ref[n],"native":v} for n,v in sorted(syms.items())
                       if n in ref and ref[n]!=v}
        moved=len(moved_symbols)
        if moved or len(blob)!=ve-vs:
            layout_deltas[name]={"old_bytes":ve-vs,"native_bytes":len(blob),
                "old_vrom":[vs,ve],"native_vrom":list(ranges[name]),
                "moved_symbols":moved_symbols}
        if (moved or len(blob)!=ve-vs) and name not in relayout:
            unresolved.setdefault(name,f"layout changed ({moved} exported offsets); review whole/partial DMA and hardcoded offsets")
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        second=dict((n,(b,s)) for n,b,s in pool.map(lambda n:one(n,2,external),candidates))
    replacements=[]
    entries={}
    for n,(blob,syms) in second.items():
        before,first_syms=first[n]
        if len(blob)!=len(before) or syms!=first_syms:
            raise ValueError(f"{n}: second-link layout drift")
        base,vs,ve,_=candidates[n]
        replacements.append(((vs,ve),ranges[n],blob))
        entries[n]={"old_vrom":[vs,ve],"native_vrom":ranges[n],"native_bytes":len(blob),
                    "sha256":hashlib.sha256(blob).hexdigest()}
    cartid=rewrite_cart(data,rows,replacements)
    cart=out/"oot64.cart";cart.write_bytes(data)
    syms=out/"native-symbols.json";syms.write_text(json.dumps(native_symbols,sort_keys=True,indent=2)+"\n")
    if source_states != {"port": source_state(ROOT), "decomp": source_state(oot)}:
        raise ValueError("source checkouts changed during asset repack")
    result={"port":port,"decomp":rev,"source_states":source_states,
            "compiler_identity":current_toolchain,"cart_id":cartid,"cart_sha256":digest(cart),
            "runtime_symbols":runtime_symbols,
            "symbols_sha256":digest(syms),"packed":entries,"retained":retained,
            "unresolved":unresolved,"coverage_complete":not unresolved,
            "layout_deltas":layout_deltas,"missing_asset_sources":report.get("asset_source_missing",[]),
            "base_cart_sha256":digest(a.base_cart), "pack_input_identity":pack_inputs,
            "wire_verified":wire_verified}
    (out/"asset-report.json").write_text(json.dumps(result,indent=2)+"\n")
    print(f"Native segments: {len(entries)} packed, {len(retained)} retained, {len(unresolved)} unresolved")
    print("Private native cart generated; not a gameplay or hardware certification.")
    return 0 if not unresolved else 2

if __name__=="__main__":
    sys.exit(main())
