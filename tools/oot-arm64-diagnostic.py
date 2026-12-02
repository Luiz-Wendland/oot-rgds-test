#!/usr/bin/env python3
"""Relink an existing, verified local ID-zero probe for diagnostic boot.

Run from the original recorded cwd, without updating its source checkouts.
Use this tool from a separate tools checkout. No game/asset object rebuild,
cart repack, in-place ELF patch, manifest rewrite or device access.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys

from native_local import digest, require_local_executable, package_library, loader_probe
from native_memory import inspect as inspect_memory
from oot_diagnostic import diagnostic_policy, linked_cart_id, matrix_binding
from oot_relink_plan import Plan, check_plan

HERE=Path(__file__).resolve().parent
FIXUPS=runpy.run_path(str(HERE/"oot-arm64-fixups.py"))
STAGE=runpy.run_path(str(HERE/"oot-arm64-stage.py"))

def unique(plan, role, name=None):
    paths=[Path(x["path"]) for x in plan["inputs"]
           if x["role"]==role and (name is None or Path(x["path"]).name==name)]
    if len(paths)!=1:
        raise ValueError("expected one recorded input: "+role+" "+str(name))
    return paths[0]

def replaced_final(plan, old, new):
    """Only the identity object, output and map paths may change."""
    argv=list(plan["commands"]["final"])
    if not argv or not all(isinstance(x,str) for x in argv):
        raise ValueError("invalid recorded link command")
    cc=unique(plan,"compiler")
    if Path(shutil.which(argv[0]) or "/nonexistent").absolute()!=cc:
        raise ValueError("recorded linker is not the verified GCC driver")
    if len(argv)<5 or argv[1]!="-no-pie":
        raise ValueError("resume supports the recorded single-driver banana-local link only")
    raw=old/"native-raw.elf"
    mapping=old/"native.map"
    identity=old/"gen/native_identity.o"
    if argv.count("-o")!=1 or argv[argv.index("-o")+1]!=str(raw):
        raise ValueError("unexpected recorded output")
    if unique(plan,"generated object","native_identity.o")!=identity:
        raise ValueError("wrong identity object")
    pairs={str(raw):str(new/"native-raw.elf"),str(identity):str(new/"native_identity.o"),
           "-Wl,-Map="+str(mapping):"-Wl,-Map="+str(new/"native.map")}
    for a in pairs:
        if argv.count(a)!=1:
            raise ValueError("missing or ambiguous final command entry: "+a)
    known={x["path"] for x in plan["inputs"]}
    for arg in argv[1:]:
        if arg in pairs or arg in known or arg in ("-no-pie","-o","-lm","-lpthread","-ldl","-lrt",
                "-Wl,-Ttext-segment=0x80400000","-Wl,--build-id=sha1",
                "-Wl,--exclude-libs,ALL","-Wl,-z,now"):
            continue
        if arg.startswith("-Wl,-T,") and arg[len("-Wl,-T,"):] in known:
            continue
        if arg.startswith("-Wl,-rpath-link,") and Path(arg[len("-Wl,-rpath-link,"):]).is_absolute():
            continue
        raise ValueError("untracked argument in recorded link: "+arg)
    return [pairs.get(x,x) for x in argv]

# This exception is deliberately narrower than a general "allow dirty" flag.
# The recorded cache is never imported or used as a linker input by resume.
# All source_state and per-file plan checks still run before and after linking.
SDK_CACHE = "tools/__pycache__/rgds_sdk.cpython-314.pyc"
SDK_SOURCE = "tools/rgds_sdk.py"
LOCAL_RENDERER = "88e438797ef7383081d522b86bcddc13e2feeaf0"
EMPTY_PATCH = hashlib.sha256(b"").hexdigest()

def verify_resume_sources(plan, pack, compile_report, report, accept_cache):
    sources=plan["build_sources"]
    roots=plan["build_checkouts"]
    compile_inputs=compile_report["build_inputs"]
    if (sources!=compile_inputs["sources"] or roots!=compile_inputs["checkouts"] or
            set(sources)!=set(roots) or
            pack.get("source_states")!={k:sources[k] for k in ("port","decomp")}):
        raise ValueError("original cart/runtime source receipts differ")
    if set(sources)!={"port","decomp","renderer"}:
        raise ValueError("unexpected source inventory for banana-local")
    if (sources["port"]["revision"]!=report["port"] or
            sources["decomp"]["revision"]!=report["decomp"] or
            sources["renderer"]["revision"]!=report["renderer"] or
            report["renderer"]!=report["native_platform"]):
        raise ValueError("original cart/runtime revision or renderer pin differs")
    exceptions=[]
    for role,state in sources.items():
        if state["modified"] is False:
            if state["patch_sha256"]!=EMPTY_PATCH or state["untracked"]:
                raise ValueError("inconsistent clean source receipt: "+role)
            continue
        if (role!="renderer" or state["modified"] is not True or
                state["patch_sha256"]!=EMPTY_PATCH or
                set(state["untracked"])!={SDK_CACHE} or
                state["revision"]!=LOCAL_RENDERER):
            raise ValueError("real source changes or unexpected untracked files: "+role)
        if not accept_cache:
            raise ValueError("only the recorded renderer SDK Python cache is untracked; "
                             "retry with explicit --accept-renderer-sdk-cache; do not delete it")
        root=Path(roots[role]).resolve(strict=True)
        cache=root/SDK_CACHE
        source=root/SDK_SOURCE
        for file in (cache,source):
            if file.resolve(strict=True)!=file or not file.is_file() or file.stat().st_nlink!=1:
                raise ValueError("unexpected renderer SDK cache/source path")
        if digest(cache)!=state["untracked"][SDK_CACHE]:
            raise ValueError("recorded renderer cache changed")
        tracked=subprocess.check_output(["git","-C",str(root),"show",
                                         state["revision"]+":"+SDK_SOURCE])
        if hashlib.sha256(tracked).hexdigest()!=digest(source):
            raise ValueError("renderer SDK helper differs from pinned source")
        if any(Path(row["path"]).resolve()==cache for row in plan["inputs"]):
            raise ValueError("renderer cache is an explicit link input")
        exceptions.append({"role":role,"path":str(cache),"sha256":digest(cache),
                           "source":str(source),"source_sha256":digest(source),
                           "reason":"recorded untracked SDK bytecode only; no tracked changes; not a linker input"})
    if accept_cache and not exceptions:
        raise ValueError("--accept-renderer-sdk-cache supplied but no matching recorded cache")
    return exceptions

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("plan",type=Path)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--defer-wire",action="append",default=[],metavar="NAME")
    p.add_argument("--accept-renderer-sdk-cache",action="store_true",
                   help="explicitly accept only the exact recorded untracked rgds_sdk CPython 3.14 cache")
    p.add_argument("--preflight-only",action="store_true",help="verify every resume input and policy without compiling or linking")
    a=p.parse_args()
    os.umask(0o077)
    path=a.plan.resolve(strict=True)
    old=path.parent
    out=a.out.resolve()
    plan,issues=check_plan(path)
    if issues:
        raise ValueError("original plan no longer matches; do not alter reports:\n"+"\n".join(issues))
    if out.exists() or out==old or out.is_relative_to(old) or old.is_relative_to(out):
        raise ValueError("use a fresh sibling output directory")
    for row in plan.get("build_checkouts",{}).values():
        root=Path(row).resolve()
        if out==root or out.is_relative_to(root) or root.is_relative_to(out):
            raise ValueError("output overlaps original source checkout")
    report_path=old/"link-report.json"
    report_hash=digest(report_path)
    r=json.loads(report_path.read_text())
    meta=plan["metadata"]
    if (r["profile"]!="banana-local" or r.get("native_cart_id")!=0 or
            r.get("first_boot_eligible") is not False or r.get("link_layout_verified") is not True or
            r.get("local_loader_verified") is not True or
            any(r.get(k)!=v for k,v in meta.items())):
        raise ValueError("expected a verified banana-local ID-zero cart link")
    original=old/"native-link-probe.elf"
    if (plan["outputs"]["elf"]!=str(original) or plan["outputs"]["elf_sha256"]!=digest(original)
            or r["elf_sha256"]!=digest(original) or linked_cart_id(original)!=0
            or plan["outputs"]["build_id"]!=r["build_id"] or
            STAGE["elf_build_id"](original)!=r["build_id"] or
            plan["outputs"]["map"]!=str(old/"native.map") or
            plan["outputs"]["map_sha256"]!=digest(old/"native.map")):
        raise ValueError("original verified ELF/map identity mismatch")
    asset_report=unique(plan,"asset report")
    assets=asset_report.parent
    pack=json.loads(asset_report.read_text())
    cart=unique(plan,"private cart")
    syms=unique(plan,"asset symbol table")
    if (cart!=assets/"oot64.cart" or syms!=assets/"native-symbols.json" or
            pack["port"]!=r["port"] or pack["decomp"]!=r["decomp"] or
            digest(asset_report)!=r["asset_report_sha256"] or
            digest(cart)!=pack["cart_sha256"] or pack["cart_sha256"]!=r["cart_sha256"] or
            digest(syms)!=pack["symbols_sha256"]):
        raise ValueError("original asset/cart/symbol identity mismatch")
    compile_report=json.loads(unique(plan,"compile report").read_text())
    cache_exceptions=verify_resume_sources(plan,pack,compile_report,r,a.accept_renderer_sdk_cache)
    if pack["compiler_identity"]!=compile_report["build_inputs"]["compiler"]:
        raise ValueError("original cart/runtime compiler provenance differs")
    diagnostic=diagnostic_policy(pack,a.defer_wire)
    identity=pack["cart_id"]
    STAGE["verify_cart"](cart,identity)
    matrix_binding(original,pack)
    sdk=unique(plan,"BananaOS SDK provenance").parent
    package=unique(plan,"renderer package metadata","renderer-commit.txt").parent
    library=package_library(package,r["renderer"])
    if r["local_library_sha256"]!=digest(library):
        raise ValueError("original renderer package changed")
    # Use exactly the fixup/ELF/memory tools proven by the original plan.
    for name in ("oot-arm64-fixups.py","native_memory.py","native_local.py","elfmini.py",
                 "oot_build_gates.py","oot_relink_plan.py"):
        if digest(HERE/name)!=digest(unique(plan,"link tool or script",name)):
            raise ValueError("resume tool differs from the verified original: "+name)
    if digest(HERE/"oot-arm64-local-launch.sh")!=r["launcher_sha256"]:
        raise ValueError("launcher differs from original recorded runtime")
    cmd=replaced_final(plan,old,out)
    # Refuse output overlap with all original file inputs.
    for row in plan["inputs"]:
        q=Path(row["path"]).resolve()
        if out==q or q.is_relative_to(out) or out.is_relative_to(q):
            raise ValueError("resume output overlaps an input")
    print(f"Verified original plan: {len(plan['inputs'])} inputs; {diagnostic['unresolved_count']} semantic/deferred reviews.")
    for exception in cache_exceptions:
        print("Recorded renderer cache exception:",exception["path"],exception["sha256"])
    print("Explicit wire deferrals:",", ".join(diagnostic["wire_deferred"]) or "none")
    if a.preflight_only:
        print("Diagnostic resume preflight passed; no files compiled or linked.")
        return 0
    out.mkdir(mode=0o700,parents=True)
    src=out/"native_identity.c"
    obj=out/"native_identity.o"
    raw=out/"native-raw.elf"
    fixed=out/"native-link-probe.elf"
    src.write_text(f"const unsigned int port_native_cart_id = {identity}u;\n")
    env={**os.environ,"LC_ALL":"C"}
    def run(argv,name):
        result=subprocess.run(argv,env=env,text=True,capture_output=True)
        (out/name).write_text(result.stdout+result.stderr)
        if result.returncode:
            raise ValueError("diagnostic relink failed: "+name)
    # Keep original discovery, overlay, generated data and all prepared
    # objects. The only C compilation is this four-byte identity constant.
    try:
        run([cmd[0],"-O2","-fno-pie","-c",str(src),"-o",str(obj)],"identity.log")
        run(cmd,"link.log")
        matrix_binding(raw,pack)
        count=FIXUPS["patch_elf"](raw,fixed,allow_local=True)
        if count!=r["resolved_static_gfx_words"] or count!=compile_report["static_fixups"]:
            raise ValueError("Gfx fixup inventory changed")
        if linked_cart_id(fixed)!=identity:
            raise ValueError("final executable did not embed real cart identity")
        memory=inspect_memory(fixed,allow_local=True)
        if not memory["fits"]:
            raise ValueError("final ELF exceeds guest memory")
        require_local_executable(fixed)
        runtime=loader_probe(fixed,sdk,library,out/"loader.log")
        deps={name:digest(file) for name,file in runtime.items()}
        if deps!=r["runtime_dependencies"]:
            raise ValueError("firmware dependency identity changed")
        _,issues=check_plan(path)
        if issues or digest(report_path)!=report_hash:
            raise ValueError("original inputs changed during diagnostic relink")
        new_id=STAGE["elf_build_id"](fixed)
        if new_id==r["build_id"]:
            raise ValueError("diagnostic relink did not produce a new build ID")
        updated=dict(r,native_cart_id=identity,diagnostic_eligible=True,diagnostic=diagnostic,
                     first_boot_eligible=False,assets_certified=False,booted=False,runnable=False,
                     build_id=new_id,elf_sha256=digest(fixed),map_sha256=digest(out/"native.map"),
                     native_memory=memory,local_loader_verified=True,
                     resumed_from_build_id=r["build_id"],
                     renderer_cache_exceptions=cache_exceptions)
        new_plan=Plan(out/"relink-plan.json",{**meta,"native_cart_id":identity,"diagnostic":diagnostic})
        new_plan.data.update(checkouts=plan["checkouts"],build_checkouts=plan["build_checkouts"],
                             build_sources=plan["build_sources"],inputs=list(plan["inputs"]),
                             invocation=[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]],
                             link_objects=plan["link_objects"],
                             commands={"discovery":plan["commands"]["discovery"],"final":cmd},
                             resumed_from=str(path),discovery_reused=True)
        for f,role in ((path,"prior verified plan"),(report_path,"prior link report"),
                       (original,"prior verified ELF"),(old/"native.map","prior verified map"),
                       (src,"diagnostic identity source"),(obj,"diagnostic identity object"),
                       (Path(__file__).resolve(),"diagnostic resume tool"),(HERE/"oot_diagnostic.py","diagnostic policy")):
            new_plan.track(f,role)
        new_plan.data["renderer_cache_exceptions"]=cache_exceptions
        for exception in cache_exceptions:
            new_plan.track(Path(exception["path"]),"recorded untracked SDK bytecode",sha=exception["sha256"])
            new_plan.track(Path(exception["source"]),"pinned SDK helper source",sha=exception["source_sha256"])
        new_plan.data["outputs"]={"elf":str(fixed),"elf_sha256":updated["elf_sha256"],
                                  "build_id":new_id,"map":str(out/"native.map"),
                                  "map_sha256":updated["map_sha256"]}
        new_plan.data["status"]="verified"
        new_plan.write()
        (out/"link-report.json").write_text(json.dumps(updated,indent=2)+"\n")
        print(f"Diagnostic relink verified: cart_id={identity:08x} build_id={new_id}")
        print(f"Outstanding reviews retained: {diagnostic['unresolved_count']}; no game or asset object rebuilt.")
        print("Assets:",assets)
        print("Renderer package:",package)
        print("Platform:",plan["build_checkouts"]["renderer"] if "renderer" in plan["build_checkouts"] else plan["build_checkouts"])
        return 0
    finally:
        for f in out.glob("*.elf"):f.chmod(0o600)
if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError,TypeError,KeyError,IndexError,subprocess.SubprocessError) as exc:
        print("Diagnostic resume:",exc,file=sys.stderr)
        sys.exit(1)
