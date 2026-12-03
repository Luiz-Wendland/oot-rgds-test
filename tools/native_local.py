"""Pinned, isolated AArch64 shared renderer packaging and link contract."""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import os
import shutil
import tempfile

from elfmini import Elf, SHF_ALLOC, SHT_REL, SHT_RELA

SONAME = "librgds64-oot-local.so.1"
INTERP = b"/lib/ld-linux-aarch64.so.1\0"
EXPORTS = {"rg64_oot_local_"+name for name in (
    "start","task","task_stats","present","sync","invalidate","depth","vi",
    "ui","menu","task_fi","menu_fps","touch_action","get_stats","failed","quit_requested","stop","destroy")}

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def elf64(path,kind):
    e=Elf(path)
    if e.bits!=64 or e.e!="<" or struct.unpack_from("<HH",e.data,16)!=(kind,183):
        raise ValueError(f"wrong AArch64 ELF type: {path.name}")
    return e

def dynamic(path):
    raw=subprocess.check_output(["readelf","-W","-d",str(path)],text=True)
    needed=re.findall(r"\(NEEDED\).*?\[([^\]]+)\]",raw)
    sonames=re.findall(r"\(SONAME\).*?\[([^\]]+)\]",raw)
    if re.search(r"\((?:RPATH|RUNPATH|TEXTREL)\)",raw) or any("/" in x for x in needed):
        raise ValueError(f"unsafe embedded library search path: {path.name}")
    return needed,sonames

def package_library(package,pin):
    package=Path(package).resolve()
    if (package/"renderer-commit.txt").read_text().strip()!=pin:
        raise ValueError("local renderer package does not match source pin")
    p=package/SONAME
    if p.is_symlink() or not p.is_file():
        raise ValueError("missing regular native renderer library")
    sums=[l.split()[0] for l in (package/"SHA256SUMS").read_text().splitlines()
          if len(l.split())==2 and l.split()[1]==SONAME]
    if sums!=[digest(p)]:
        raise ValueError("native renderer package checksum mismatch")
    elf64(p,3)
    needed,sonames=dynamic(p)
    if sonames!=[SONAME] or "libc.so.6" not in needed:
        raise ValueError("wrong native DSO SONAME or libc")
    exported=set()
    for line in subprocess.check_output(["readelf","-W","--dyn-syms",str(p)],text=True).splitlines():
        words=line.split()
        if len(words)<8 or not re.fullmatch(r"\d+:",words[0]) or words[4] not in ("GLOBAL","WEAK") or words[6]=="UND":
            continue
        name=words[7].split("@",1)[0]
        if words[6]=="ABS" and name in ("RGDS64_LOCAL_1","RGDS64_LOCAL_2","RGDS64_LOCAL_3","RGDS64_LOCAL_4"):
            continue
        version="RGDS64_LOCAL_4" if name=="rg64_oot_local_touch_action" else "RGDS64_LOCAL_3" if name in ("rg64_oot_local_task_fi","rg64_oot_local_menu_fps") else "RGDS64_LOCAL_2" if name=="rg64_oot_local_menu" else "RGDS64_LOCAL_1"
        if words[7]!=name+"@@"+version:
            raise ValueError("native DSO symbol version mismatch: "+words[7])
        exported.add(name)
    if exported!=EXPORTS:
        raise ValueError("native renderer exported ABI mismatch")
    return p

def firmware_library(rootfs,soname):
    candidates=[]
    for p in rootfs.rglob(soname+"*"):
        if p.is_symlink() or not p.is_file():
            continue
        try:
            elf64(p,3)
            if dynamic(p)[1]==[soname]:
                candidates.append(p)
        except (OSError,ValueError,subprocess.CalledProcessError):
            continue
    if len(candidates)!=1:
        raise ValueError(f"expected one actual firmware {soname}, found {len(candidates)}")
    return candidates[0]

# The provenance text includes host-specific absolute paths. Compare
# pinned input archive content, not path spelling, between independently
# prepared copies of an otherwise identical release-derived SDK.
SDK_ARCHIVES={
    "banana-rgds-plus-0.5.3.6.update.tar":"b5320bcc65b3fc2726d308db8a95e544cc705f074c4e593dc1b08d1c4e2d4689",
    "banana-rgds-plus-0.6.0.update.tar":"fcbaaff771f76364ffe3042ffdaffca75da243eccb18a5051fe58330bc0e7569",
    "aarch64--glibc--stable-2025.08-1.tar.xz":"dfb47eee874eef9e8a7fc042eee4e0a183f444b6bcde6a82fef8f009918389c9",
    "mesa-25.0.7.tar.xz":"592272df3cf01e85e7db300c449df5061092574d099da275d19e97ef0510f8a6",
    "SDL2-2.32.10.tar.gz":"5f5993c530f084535c65a6879e9b26ad441169b3e25d789d83287040a9ca5165",
}
def sdk_inputs(provenance):
    lines=Path(provenance).read_text().splitlines()
    first=lines[0] if lines else ""
    version=re.fullmatch(r"BananaOS RG DS Plus v(0\.5\.3\.6|0\.6\.0); Buildroot 2026\.02\.3",first)
    if not version:
        raise ValueError("unrecognized BananaOS SDK manifest")
    release=f"banana-rgds-plus-{version[1]}.update.tar"
    expected={k:v for k,v in SDK_ARCHIVES.items() if not k.startswith("banana-rgds-plus-") or k==release}
    actual={}
    for line in lines[1:]:
        m=re.fullmatch(r"([0-9a-f]{64})  (.+)",line)
        if not m:continue
        name=Path(m[2]).name
        if name not in SDK_ARCHIVES:continue
        if name in actual:raise ValueError("duplicate SDK archive hash")
        actual[name]=m[1]
    if actual!=expected:raise ValueError("SDK archive identity mismatch")
    return actual

def verify_sdk_pair(sdk,package,pin):
    local=Path(sdk)/"provenance.txt"
    published=Path(package)/"provenance.txt"
    recipe=json.loads((Path(package)/"native-recipe.json").read_text())
    if recipe.get("renderer")!=pin or recipe.get("sdk_sha256")!=digest(published):
        raise ValueError("renderer SDK provenance checksum mismatch")
    if sdk_inputs(local)!=sdk_inputs(published):
        raise ValueError("renderer package was built against different pinned SDK inputs")
    # New release assemblies include the firmware graphics DSO hashes.
    # If recorded, compare them with the actual link-rootfs files as well.
    sonames={"libEGL.so.1":"libEGL.so.1","libGLESv2.so.2":"libGLESv2.so.2","libSDL2-2.0.so.0":"libSDL2-2.0.so.0"}
    seen=set()
    for line in published.read_text().splitlines():
        m=re.fullmatch(r"([0-9a-f]{64})  (.+)",line)
        if not m:continue
        name=Path(m[2]).name
        for prefix,soname in sonames.items():
            if name==prefix or name.startswith(prefix+"."):
                if soname in seen or digest(firmware_library(Path(sdk)/"rootfs",soname))!=m[1]:
                    raise ValueError("SDK firmware DSO hash mismatch: "+soname)
                seen.add(soname)
    if seen and seen!=set(sonames.values()):
        raise ValueError("incomplete recorded graphics DSO hashes")

def link_inputs(sdk,package,pin):
    rootfs=Path(sdk).resolve()/"rootfs"
    if not rootfs.is_dir():
        raise ValueError("release-derived BananaOS rootfs required")
    loader=rootfs/"lib/ld-linux-aarch64.so.1"
    if not loader.exists() and not loader.is_symlink():
        raise ValueError("BananaOS AArch64 dynamic loader missing")
    dso=package_library(package,pin)
    # Do not mix a freshly built game with a DSO from a different release
    # SDK. A same-binary firmware A/B runs the original staged package
    # unchanged; it does not use this rebuild/link path.
    verify_sdk_pair(sdk,dso.parent,pin)
    libs=[firmware_library(rootfs,name) for name in ("libdrm.so.2","libasound.so.2")]
    dirs={rootfs/"lib",rootfs/"usr/lib",dso.parent,*[p.parent for p in libs]}
    for name in dynamic(dso)[0]:
        if name.startswith(("libEGL","libGLES","libSDL")):
            dirs.add(firmware_library(rootfs,name).parent)
    # Absolute library file arguments resolve to their SONAME. rpath-link
    # affects the linker only: no build-host paths enter the executable.
    flags=["-Wl,-rpath-link,"+str(p) for p in sorted(dirs)]
    return dso,libs,flags

def interpreter(e):
    off=struct.unpack_from("<Q",e.data,32)[0]
    stride,count=struct.unpack_from("<HH",e.data,54)
    if stride<56 or not count or off+stride*count>len(e.data):
        raise ValueError("invalid ELF program headers")
    result=[]
    for i in range(count):
        kind,_,pos,_,_,size,_,_=struct.unpack_from("<IIQQQQQQ",e.data,off+i*stride)
        if kind==3:
            if not size or pos+size>len(e.data):
                raise ValueError("invalid PT_INTERP")
            result.append(e.data[pos:pos+size])
    return result

def require_local_executable(path):
    e=elf64(path,2)
    if interpreter(e)!=[INTERP]:
        raise ValueError("local game needs one normal AArch64 glibc interpreter")
    needed,soname=dynamic(path)
    if soname or SONAME not in needed or "libc.so.6" not in needed:
        raise ValueError("local game does not depend on the native renderer and shared libc")
    return e

def dynamic_relocations(e):
    # Refuse packed RELR until its targets are decoded. All ordinary
    # dynamic relocation destinations are full-width virtual addresses.
    for s in e.sections:
        if not s.flags&SHF_ALLOC:
            continue
        if s.type==19: # SHT_RELR
            raise ValueError("packed dynamic RELR unsupported for native Gfx fixups")
        if s.type not in (SHT_REL,SHT_RELA):
            continue
        width=16 if s.type==SHT_REL else 24
        stride=s.entsize or width
        if stride<width or s.size%stride:
            raise ValueError("invalid allocated dynamic relocation section")
        for k in range(0,s.size,stride):
            yield struct.unpack_from("<Q",e.data,s.off+k)[0]

def loader_probe(exe,sdk,library,log):
    # Invoke the firmware loader itself: --list never calls the game entry
    # point. Explicit search roots avoid QEMU/host cache fallbacks.
    qemu=shutil.which("qemu-aarch64")
    if not qemu:
        raise ValueError("install qemu-aarch64 for the BananaOS loader audit")
    rootfs=Path(sdk).resolve()/"rootfs"
    loader=rootfs/"lib/ld-linux-aarch64.so.1"
    elf64(loader,3)
    library=Path(library).resolve()
    env={k:v for k,v in os.environ.items()
         if not k.startswith(("LD_","QEMU_"))}
    search=":".join(map(str,(library.parent,rootfs/"lib",rootfs/"usr/lib")))
    with tempfile.TemporaryDirectory(prefix="oot-loader-") as td:
        probe=Path(td)/"game.elf"
        shutil.copyfile(exe,probe)
        probe.chmod(0o700)
        cmd=[qemu,str(loader),"--inhibit-cache","--library-path",search,
             "--list",str(probe)]
        r=subprocess.run(cmd,env=env,text=True,capture_output=True,timeout=30)
    msg=r.stdout+r.stderr
    log.write_text(msg)
    if r.returncode or re.search(r"not found|undefined symbol|version .*not found|cannot open",msg,re.I):
        raise ValueError("native game loader audit failed; inspect loader.log")
    paths={}
    for line in r.stdout.splitlines():
        match=re.fullmatch(r"\s*(.+?) => (.+) \(0x[0-9a-f]+\)\s*",line)
        if not match:
            if re.fullmatch(r"\s*linux-vdso\.so\.1 \(0x[0-9a-f]+\)\s*",line):
                continue
            raise ValueError("unrecognized firmware loader trace; inspect loader.log")
        name,p=match.groups()
        path=Path(p).resolve(strict=True)
        if name in paths or (path!=library and not path.is_relative_to(rootfs)):
            raise ValueError(f"unexpected firmware library resolution: {name} => {p}")
        elf64(path,3)
        if name == "/lib/ld-linux-aarch64.so.1" and path == loader.resolve():
            name = loader.name
            if name in paths:
                raise ValueError("duplicate firmware loader resolution")
        paths[name]=path
    needed,_=dynamic(exe)
    if paths.get(SONAME)!=library or not set(needed).issubset(paths) or loader.resolve() not in paths.values():
        raise ValueError("incomplete firmware library resolution; inspect loader.log")
    return paths
