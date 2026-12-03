#!/usr/bin/env python3
"""Private BananaOS AArch64 build, following the proven SM64 SDK workflow.

No ROM, generated object, native cart or game ELF is downloaded or uploaded.
Coverage rejection stops normal builds. Explicit diagnostic mode keeps
outstanding semantic reviews and requires the isolated diagnostic stage.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import subprocess
import sys
import tempfile
import time

from elfmini import Elf
from native_local import link_inputs, package_library, require_local_executable, loader_probe

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
ABI=runpy.run_path(str(HERE/"arm64-abi-check.py"))
COMPILE=runpy.run_path(str(HERE/"oot-arm64-compile.py"))
PACK=runpy.run_path(str(HERE/"oot-arm64-assets.py"))
STAGE=runpy.run_path(str(HERE/"oot-arm64-stage.py"))
RENDERER=COMPILE["RENDERER_PIN"]
ROM_MD5="721fdcc6f5f34be55c43a807f2a16af4"

def output(*args):
    return subprocess.check_output([str(a) for a in args],text=True).strip()

def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def sdk_tools(sdk,renderer_source=None):
    # Same release-derived toolchain.cmake as the working SM64 recipe.
    # Do not resolve the Bootlin compiler's multicall symlink for argv[0].
    if renderer_source:
        shared=runpy.run_path(str(renderer_source/"tools/rgds_sdk.py"))
        shared["sdk_release"](sdk)
        cfg=shared["sdk_paths"](sdk,("CMAKE_C_COMPILER","CMAKE_SYSROOT"),make_safe=True)
    else:
        cfg={}
        for line in (sdk/"toolchain.cmake").read_text().splitlines():
            m=re.fullmatch(r'set\((CMAKE_C_COMPILER|CMAKE_SYSROOT) "([^"\r\n]+)"\)',line)
            if m:
                if m[1] in cfg:
                    raise ValueError("duplicate SDK toolchain setting")
                cfg[m[1]]=Path(os.path.abspath(m[2]))
        if set(cfg)!={"CMAKE_C_COMPILER","CMAKE_SYSROOT"}:
            raise ValueError("incomplete BananaOS SDK toolchain.cmake")
        for x in cfg.values():
            if not x.resolve(strict=True).is_relative_to(sdk):
                raise ValueError("SDK points outside its root")
    cc=cfg["CMAKE_C_COMPILER"]
    if not cc.name.endswith("gcc") or not os.access(cc,os.X_OK):
        raise ValueError("invalid SDK C compiler")
    if not renderer_source and (not (sdk/"provenance.txt").is_file() or "BananaOS RG DS Plus v0.5.3.6" not in (sdk/"provenance.txt").read_text()):
        raise ValueError("legacy worker build still requires the original BananaOS 0.5.3.6 SDK")
    target=ABI["compiler"]([str(cc)])
    if Path(output(cc,"-print-sysroot")).resolve()!=cfg["CMAKE_SYSROOT"].resolve():
        raise ValueError("compiler sysroot differs from SDK manifest")
    tools={"gcc":cc}
    for name in ("nm","ld","objcopy","readelf","ar"):
        path=cc.with_name(cc.name.removesuffix("gcc")+name)
        if not os.access(path,os.X_OK) or not path.resolve().is_relative_to(sdk):
            raise ValueError("missing SDK tool "+name)
        tools[name]=path
    return tools,target

def clean_revision(repo,expected=None):
    rev=output("git","-C",repo,"rev-parse","HEAD")
    if expected and rev!=expected:
        raise ValueError(f"expected pinned source revision {expected}")
    if output("git","-C",repo,"status","--porcelain","--untracked-files=no"):
        raise ValueError(f"tracked source changes in {repo.name}; use a clean revision")
    return rev

def static_deps(deps,tools):
    for rel in ("include/xf86drm.h","include/libdrm/drm.h","include/alsa/asoundlib.h"):
        if not (deps/rel).is_file():
            raise ValueError("missing native header "+rel)
    archives=[deps/"lib/libdrm.a",deps/"lib/libasound.a"]
    for path in archives:
        members=output(tools["ar"],"t",path).splitlines()
        headers=output(tools["readelf"],"-h",path)
        machines=re.findall(r"^\s*Machine:\s*(.*?)\s*$",headers,re.M)
        if not members or len(machines)!=len(members) or any(m!="AArch64" for m in machines):
            raise ValueError(f"not a complete AArch64 static archive: {path.name}")
    # A genuine compile/link probe, not merely existence of the archives.
    # Never execute: the probe deliberately references DRM and ALSA APIs.
    with tempfile.TemporaryDirectory(prefix="oot-native-sdk-") as d:
        src=Path(d)/"probe.c";exe=Path(d)/"probe"
        src.write_text('#include <xf86drm.h>\n#include <alsa/asoundlib.h>\n'
                       'int main(void){snd_pcm_t *p=0;drmVersionPtr v=drmGetVersion(-1);'
                       'if(v)drmFreeVersion(v);return snd_pcm_open(&p,"default",SND_PCM_STREAM_PLAYBACK,0);}\n')
        subprocess.run([str(tools["gcc"]),"-mcpu=cortex-a55","-static","-no-pie",
                        "-I"+str(deps/"include"),"-I"+str(deps/"include/libdrm"),str(src),
                        *map(str,archives),"-lm","-pthread","-ldl","-lrt","-o",str(exe)],check=True)
        STAGE["executable"](exe)
    return {p.name:sha(p) for p in archives}

def verify_inputs(a):
    port=clean_revision(ROOT)
    clean_revision(a.oot,ABI["PIN"])
    local=a.profile=="banana-local"
    renderer_pin=COMPILE["renderer_pin"](a.profile)
    clean_revision(a.renderer_source,renderer_pin)
    platform=renderer_pin if local else clean_revision(a.platform_source,COMPILE["PLATFORM_PIN"]) if a.platform_source else None
    tools,target=sdk_tools(a.sdk,a.renderer_source if local else None)
    if a.rom.stat().st_size!=33554432:
        raise ValueError("expected private 32 MiB USA Rev 1.1 z64 ROM")
    with a.rom.open("rb") as f:
        if hashlib.file_digest(f,"md5").hexdigest()!=ROM_MD5:
            raise ValueError("ROM does not match pinned USA Rev 1.1 checksum")
    with a.rom.open("rb") as f, a.base_cart.open("rb") as c:
        if f.read(64)!=c.read(64):
            raise ValueError("base cart header differs from the verified ROM")
    reference=a.oot/"build/ntsc-1.1/oot-ntsc-1.1.elf"
    e=Elf(reference)
    if e.bits!=32 or e.e!=">" or int.from_bytes(e.data[18:20],"big")!=8:
        raise ValueError("missing matching MIPS reference ELF")
    symbols={n:v for n,v,*_ in e.symbols() if n in ("_dmadataSegmentRomStart","_dmadataSegmentRomEnd")}
    data,rows=PACK["read_cart"](a.base_cart,symbols["_dmadataSegmentRomStart"],symbols["_dmadataSegmentRomEnd"])
    if not rows or not (a.oot/"extracted/ntsc-1.1/assets").is_dir() or not (a.oot/"build/ntsc-1.1/dmadata_table_spec.h").is_file():
        raise ValueError("prepare the original private reference build and extracted assets")
    if a.native_clean:
        import oot_native_wire as wire
        spec=PACK["parse_spec"](subprocess.check_output(
            [str(tools["gcc"]),*ABI["DEFS"],"-E","-P","-x","c","-I"+str(a.oot),str(a.oot/"spec/spec")],text=True))
        wire.validate_spec(spec)
        refs={n:v for n,v,*_ in e.symbols()}
        sections={s.name[2:]:s for s in e.sections if s.name.startswith("..")}
        for name in sorted(wire.HINTS):
            wire.verify_hint(name,a.oot,e,sections.get(name),rows,data,
                             refs[f"_{name}SegmentRomStart"],refs[f"_{name}SegmentRomEnd"])
        print("Native-clean: verified both original byte-wire hints before object compilation.",flush=True)
        print("Native-clean: exact diagnostic deferrals: "+", ".join(sorted(wire.DEFERRED)),flush=True)
    COMPILE["game_files"](a.oot)
    STAGE["executable"](a.audio)
    worker_sum=local_sum=None
    if local:
        library,firmware,flags=link_inputs(a.sdk,a.local_package,renderer_pin)
        local_sum=sha(library)
        if a.worker:
            raise ValueError("banana-local must not receive a graphics worker")
        for rel in ("include/xf86drm.h","include/libdrm/drm.h","include/alsa/asoundlib.h"):
            if not (a.deps/rel).is_file():
                raise ValueError("missing native header "+rel)
        # Link and trace a real firmware-backed fixed-address executable
        # before the private game/asset compilation. No game or ROM data.
        with tempfile.TemporaryDirectory(prefix="oot-local-preflight-") as d:
            src=Path(d)/"probe.c";exe=Path(d)/"probe"
            src.write_text('#include "rg64_oot_local.h"\n#include <xf86drm.h>\n#include <alsa/asoundlib.h>\n'
                           'int main(void){snd_pcm_t *p=0;drmVersionPtr v=drmGetVersion(-1);'
                           'if(v)drmFreeVersion(v);return rg64_oot_local_failed(0)+'
                           'snd_pcm_open(&p,"default",SND_PCM_STREAM_PLAYBACK,0);}\n')
            subprocess.run([str(tools["gcc"]),"-mcpu=cortex-a55","-fno-pie","-no-pie",
                           "-Wl,-Ttext-segment=0x80400000","-Wl,-z,now",*flags,
                           "-I"+str(a.renderer_source/"include"),"-I"+str(a.deps/"include"),
                           "-I"+str(a.deps/"include/libdrm"),str(src),str(library),
                           *map(str,firmware),"-lm","-pthread","-ldl","-lrt","-o",str(exe)],check=True)
            require_local_executable(exe)
            loader_probe(exe,a.sdk,library,Path(d)/"loader.log")
        deps={p.name:sha(p) for p in firmware}
    else:
        if not a.worker or a.local_package:
            raise ValueError("banana-zc requires the v4 worker, not a local package")
        STAGE["executable"](a.worker)
        if (a.worker.parent/"renderer-commit.txt").read_text().strip()!=renderer_pin:
            raise ValueError("worker is not from the pinned renderer")
        worker_sum=sha(a.worker)
        expected=[l.split()[0] for l in (a.worker.parent/"SHA256SUMS").read_text().splitlines()
                  if len(l.split())==2 and l.split()[1]=="rgds64-oot-zc"]
        if expected!=[worker_sum]:
            raise ValueError("worker checksum does not match package")
        deps=static_deps(a.deps,tools)
    return tools,{"port":port,"decomp":ABI["PIN"],"renderer":renderer_pin,"native_platform":platform,
                  "profile":a.profile,"compiler_target":target,
                  "sdk_provenance_sha256":sha(a.sdk/"provenance.txt"),"base_cart_sha256":sha(a.base_cart),
                  "worker_sha256":worker_sum,"local_library_sha256":local_sum,
                  "audio_sha256":sha(a.audio),"deps_sha256":deps,
                  "reference_elf_sha256":sha(reference),"dma_entries":len(rows)}

def reuse(path,scope,identity):
    r=json.loads((path/"compile-report.json").read_text())
    if (r.get("port")!=identity["port"] or r.get("decomp")!=identity["decomp"] or
        r.get("compiler_target")!=identity["compiler_target"] or r.get("scope")!=scope or
        r.get("failures") or r.get("compiled")!=r.get("total") or not r.get("total") or
        not r.get("static_fixup_lowering")):
        raise ValueError("cannot reuse an incomplete or mismatched "+scope+" compile report")
    if scope=="assets" and r.get("asset_limit")!=0:
        raise ValueError("cannot reuse a limited asset inventory")
    if scope=="all" and (r.get("profile")!=identity["profile"] or r.get("renderer")!=identity["renderer"] or
                         r.get("native_platform")!=identity["native_platform"]):
        raise ValueError("cannot reuse wrong runtime profile")
    # Individual object hashes are revalidated by the packer/linker.

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("oot",type=Path)
    ap.add_argument("--profile",choices=("banana-zc","banana-local"),default="banana-zc")
    ap.add_argument("--worker",type=Path)
    ap.add_argument("--local-package",type=Path)
    for name in ("sdk","deps","renderer-source","rom","base-cart","audio","out"):
        ap.add_argument("--"+name,type=Path,required=True)
    ap.add_argument("--platform-source",type=Path,help="pinned RGDS64 native-portability checkout for common menu input")
    ap.add_argument("--review",type=Path)
    ap.add_argument("--native-clean",action="store_true",help="use pinned native-clean wire contract (diagnostic only)")
    ap.add_argument("--reuse-cart",type=Path,help="reuse identical validated asset cart from a prior private build")
    ap.add_argument("--diagnostic",action="store_true",help="stage an isolated diagnostic-only local build")
    ap.add_argument("--defer-wire",action="append",default=[],metavar="NAME")
    ap.add_argument("--asset-objects",type=Path,help="reuse a complete local asset compile from this exact revision")
    ap.add_argument("--game-objects",type=Path,help="reuse a complete local runtime compile from this exact revision")
    ap.add_argument("--reuse-asset-inputs", type=Path, help="reuse matching individual asset objects from a previous private compile")
    ap.add_argument("--reuse-game-inputs", type=Path, help="reuse matching individual game objects from a previous private compile; always recompile platform")
    ap.add_argument("--jobs",type=int,default=6)
    ap.add_argument("--check-only",action="store_true")
    a=ap.parse_args()
    if a.native_clean:
        import oot_native_wire
        if not a.diagnostic or a.defer_wire:
            ap.error("native-clean requires --diagnostic and supplies its exact named wire deferrals")
        a.defer_wire=sorted(oot_native_wire.DEFERRED)
    if (a.diagnostic and a.profile!="banana-local") or (a.defer_wire and not a.diagnostic):
        ap.error("diagnostic mode requires banana-local; --defer-wire requires --diagnostic")
    if not 1<=a.jobs<=32:
        ap.error("--jobs must be 1..32")
    if (a.asset_objects and a.reuse_asset_inputs) or (a.game_objects and a.reuse_game_inputs):
        ap.error("choose whole-report reuse or per-unit reuse for each stage")
    for key,val in vars(a).items():
        if isinstance(val,Path):
            setattr(a,key,val.resolve())
    if a.profile=="banana-local":
        if not a.local_package or a.worker or (a.platform_source and a.platform_source!=a.renderer_source):
            ap.error("local mode needs --local-package and one shared renderer source; no --worker")
        a.platform_source=a.renderer_source
    elif not a.worker or a.local_package:
        ap.error("worker mode needs --worker, not --local-package")
    inputs=(ROOT,a.oot,a.sdk,a.deps,a.renderer_source,a.rom,a.base_cart,a.audio,
            *[x for x in (a.worker,a.local_package,a.platform_source,a.review,a.asset_objects,a.game_objects,a.reuse_asset_inputs,a.reuse_game_inputs,a.reuse_cart) if x])
    if a.out.exists() or any(a.out==x or a.out.is_relative_to(x) or x.is_relative_to(a.out) for x in inputs):
        ap.error("new output directory must be isolated from all source/input trees")
    os.umask(0o077)
    tools,identity=verify_inputs(a)
    for path,scope in ((a.asset_objects,"assets"),(a.game_objects,"all")):
        if path:
            reuse(path,scope,identity)
    for path in (a.reuse_asset_inputs,a.reuse_game_inputs):
        if path:
            COMPILE["Previous"](path)  # validate the private donor receipt before --check-only
    print(f"Private AArch64 {a.profile} SDK, ROM, DMA inventory and graphics preflight passed.",flush=True)
    if a.check_only:
        return 0
    a.out.mkdir(mode=0o700,parents=True,exist_ok=False)
    receipt=dict(identity,steps=[],first_boot_staged=False)
    report=a.out/"build-receipt.json"
    def save():
        report.write_text(json.dumps(receipt,indent=2)+"\n")
    def run(name,script,*args,accept=(0,)):
        start=time.monotonic()
        cmd=[sys.executable,str(HERE/script),*map(str,args)]
        print("Native phase:",name,flush=True)
        log=a.out/(name+".log")
        with log.open("w") as f:
            f.write(shlex.join(cmd)+"\n");f.flush()
            rc=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT).returncode
        receipt["steps"].append({"phase":name,"exit":rc,"seconds":round(time.monotonic()-start,2)})
        save()
        if rc not in accept:
            print(f"Phase {name} stopped ({rc}); inspect private {log.name}",file=sys.stderr)
            raise SystemExit(rc)
    save()
    common=["--cc",str(tools["gcc"]),"--nm",str(tools["nm"]),"--jobs",a.jobs]
    assets=a.asset_objects or a.out/"asset-objects"
    if not a.asset_objects:
        run("assets-compile","oot-arm64-compile.py",a.oot,"--scope","assets","--out",assets,*common,
            *(["--reuse-objects",a.reuse_asset_inputs] if a.reuse_asset_inputs else []))
    game=a.game_objects or a.out/"game-objects"
    if not a.game_objects:
        run("game-compile","oot-arm64-compile.py",a.oot,"--profile",a.profile,"--renderer-source",a.renderer_source,
            "--deps",a.deps,"--out",game,*common,
            *(["--sdk",a.sdk] if a.profile=="banana-local" else []),
            *(["--platform-source",a.platform_source] if a.platform_source else []),
            *(["--reuse-objects",a.reuse_game_inputs] if a.reuse_game_inputs else []))
    link_flags=(["--local-package",a.local_package,"--sdk",a.sdk] if a.profile=="banana-local" else [])
    probe=a.out/"runtime-layout"
    run("runtime-layout","oot-arm64-link.py",a.oot,game,"--out",probe,
        "--cc",tools["gcc"],"--objcopy",tools["objcopy"],*link_flags)
    cart=a.out/"native-cart"
    run("assets-pack","oot-arm64-assets.py",a.oot,assets,"--base-cart",a.base_cart,"--out",cart,
        "--runtime-probe",probe,"--cc",tools["gcc"],"--ld",tools["ld"],"--jobs",a.jobs,
        *(["--review",a.review] if a.review else []),
        *(["--native-clean"] if a.native_clean else []),
        *(["--reuse-cart",a.reuse_cart] if a.reuse_cart else []),accept=(0,2) if a.diagnostic else (0,))
    diag_flags=(["--diagnostic",*[x for n in a.defer_wire for x in ("--defer-wire",n)]]
                if a.diagnostic else [])
    linked=a.out/"native-link"
    run("game-link","oot-arm64-link.py",a.oot,game,"--native-assets",cart,"--out",linked,
        "--cc",tools["gcc"],"--objcopy",tools["objcopy"],
        *link_flags,*diag_flags)
    if a.profile=="banana-local":
        dest=a.out/("ZeldaOoT-ZC-ARM64-diagnostic-local" if a.diagnostic else "ZeldaOoT-ZC-ARM64-local")
        run("first-boot-stage","oot-arm64-stage.py",linked,cart,dest,"--audio",a.audio,
            "--local-package",a.local_package,"--platform-source",a.renderer_source,
            *(["--diagnostic"] if a.diagnostic else []))
    else:
        dest=a.out/"ZeldaOoT-ZC-ARM64-first"
        run("first-boot-stage","oot-arm64-stage.py",linked,cart,a.worker,dest,"--audio",a.audio)
    receipt["first_boot_staged"]=not a.diagnostic
    receipt["diagnostic_staged"]=a.diagnostic
    save()
    print("Private first-boot installation staged (not booted). Use BananaOS Ports:",dest)
    return 0

if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        print(f"Native build preflight: {exc}",file=sys.stderr)
        sys.exit(1)
