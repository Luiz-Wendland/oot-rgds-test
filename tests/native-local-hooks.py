#!/usr/bin/env python3
"""Run the actual game-facing hooks with a real RGDS64 DSO, without ROM."""
import argparse
import os
import json
import shutil
from pathlib import Path
import runpy
import subprocess
import struct
import sys
import zlib

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from native_local import require_local_executable, SONAME, digest, package_library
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
    flags=["gcc","-std=gnu11","-O2","-g","-fno-pie","-no-pie","-Wl,-z,now","-Wl,--build-id=sha1",
           "-Wl,-Ttext-segment=0x80400000","-Wl,-T,"+str(ROOT/"tools/oot-zc-sections.ld"),
           "-Wl,--export-dynamic","-DTARGET_RGDS","-DTARGET_RGDS_ZC",
           "-DTARGET_RGDS_LOCAL","-DTARGET_RGDS_NATIVE_AUDIT",
           "-I"+str(ROOT/"port"),"-I"+str(ROOT/"platform"),"-I"+str(renderer/"include"),
           "-I"+str(renderer/"ports/common")]
    sources=[ROOT/"tests/native-local-hooks.c",ROOT/"port/rgds/native_runtime.c",
             ROOT/"port/frame_interp.c",ROOT/"port/rgds/fi_export.c",ROOT/"port/rgds/launch_guard.c",renderer/"ports/common/rgds_menu.c",renderer/"ports/common/rgds_memory.c"]
    subprocess.run([*flags,*map(str,sources),str(library),"-lm","-pthread","-o",str(raw)],check=True)
    require_local_executable(raw)
    imports=subprocess.check_output(["nm","-D",str(raw)],text=True)
    assert "rg64_oot_local_menu_fps@RGDS64_LOCAL_3" in imports
    assert "rg64_oot_local_task_fi@RGDS64_LOCAL_3" in imports
    assert "rg64_oot_local_touch_action@RGDS64_LOCAL_4" in imports
    assert "rg64_oot_local_task@RGDS64_LOCAL_1" in imports
    assert "rg64_zc_" not in imports and "memfd_create" not in imports
    assert "socket@" not in imports and "socketpair@" not in imports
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
    work=out/"fixture";work.mkdir()
    result=subprocess.run([str(exe)],env=env,cwd=work,check=True,timeout=60,
                          stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    print(result.stdout,end="")
    if env.get("RGDS_TEST_FI")=="1":
        import re
        assert re.search(r"\[native-fi\].*batches=[1-9][0-9]*",result.stdout), "no isolated pose batch admitted"
    if env.get("RGDS_TEST_FI")=="1":
        assert re.search(r"\[native-fi-schedule\].*intermediate_draws=[1-9][0-9]*",result.stdout), "no owner intermediate draw"
    if env.get("RGDS_TEST_DOBRA")=="1":
        import re
        assert re.search(r"\[native-dobra\] submitted=[1-9][0-9]* bad=0 compose_failed=0 swap_failed=0 blocked=0",result.stdout), result.stdout
        assert re.search(r"\[native-fi\].*intermediate_presents=[1-9][0-9]*",result.stdout), result.stdout
    # Exercise the real staging script with explicitly synthetic inputs.
    # No private ROM, assets, genuine link report or game executable exists
    # in this test. The fixture is not eligible for a real game boot.
    package=out/"synthetic-package";package.mkdir()
    pin=subprocess.check_output(["git","-C",str(renderer),"rev-parse","HEAD"],text=True).strip()
    shutil.copyfile(library,package/SONAME)
    (package/"renderer-commit.txt").write_text(pin+"\n")
    (package/"SHA256SUMS").write_text(digest(package/SONAME)+"  "+SONAME+"\n")
    assert package_library(package,pin)==package/SONAME
    linked=out/"synthetic-link";linked.mkdir()
    assets=out/"synthetic-assets";assets.mkdir()
    shutil.copyfile(exe,linked/"native-link-probe.elf")
    payload=b"ROM-FREE STAGE FIXTURE"*4
    cart_id=zlib.crc32(payload)
    cart=assets/"oot64.cart"
    cart.write_bytes(payload+struct.pack("<16sIIII",b"OOT64-CART-v1",1,len(payload)+32,cart_id,0))
    report={"coverage_complete":True,"unresolved":[],"cart_id":cart_id,"port":"synthetic",
            "decomp":"synthetic","cart_sha256":digest(cart)}
    build_id=subprocess.check_output(["readelf","-n",str(exe)],text=True).split("Build ID: ",1)[1].split()[0]
    (assets/"asset-report.json").write_text(json.dumps(report))
    receipt={"profile":"banana-local","first_boot_eligible":True,"link_layout_verified":True,
             "native_cart_id":cart_id,"port":"synthetic","decomp":"synthetic","build_id":build_id,
             "launcher_sha256":digest(ROOT/"tools/oot-arm64-local-launch.sh"),"renderer":pin,"native_platform":pin,
             "asset_report_sha256":digest(assets/"asset-report.json"),"cart_sha256":digest(cart),
             "elf_sha256":digest(linked/"native-link-probe.elf"),
             "local_library_sha256":digest(package/SONAME),"local_loader_verified":True}
    (linked/"link-report.json").write_text(json.dumps(receipt))
    # Use the actual AArch64 fixture as an unexecuted audio placeholder.
    dest=out/"ZeldaOoT-ZC-ARM64-synthetic"
    subprocess.run([sys.executable,str(ROOT/"tools/oot-arm64-stage.py"),str(linked),
        str(assets),str(dest),"--audio",str(exe),"--local-package",str(package),
        "--platform-source",str(renderer)],check=True)
    assert (dest/SONAME).is_file() and not (dest/"rgds64-oot-zc").exists()
    provenance=json.loads((dest/"native-provenance.json").read_text())
    assert provenance["profile"]=="banana-local" and not provenance["booted"]
    assert provenance["sha256"][SONAME]==digest(package/SONAME)
    assert provenance["build_id"]==build_id
    subprocess.run([sys.executable,str(ROOT/"tools/oot-arm64-stage.py"),"--verify-package",str(dest)],check=True)
    subprocess.run(["sh","-n",str(dest/"launch-zc.sh")],check=True)
    # Deliberately bypass physical panel handoff on the headless CI host.
    env["RGDS_MENU_PANEL"]="top"
    session=dest/"zc-session.log"
    session.write_text("prior session\n")
    try:
        subprocess.run(["sh",str(dest/"launch-zc.sh")],env=env,check=True,timeout=60)
    finally:
        if session.is_file():
            print(session.read_text(),end="")
    assert "Actual OoT local hooks:" in session.read_text()
    previous=list(dest.glob("zc-session.previous.*"))
    assert len(previous)==1 and previous[0].read_text()=="prior session\n"
    session.unlink()
    session.symlink_to(previous[0].name)
    bad=subprocess.run(["sh",str(dest/"launch-zc.sh")],env=env,timeout=60)
    assert bad.returncode==74 and previous[0].read_text()=="prior session\n"
    print("Native linked-hook integration, dynamic ELF guards and worker-free stage passed")

if __name__=="__main__":
    main()
