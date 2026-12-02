#!/usr/bin/env python3
"""Link the real private AArch64 object inventory, but never boot it.

Requires a successful all-unit compile report from this exact checkout.
Regenerates native overlay ranges and linker symbols. Resolves checked Gfx
guest words in a separate ELF. Output files have no executable permission;
the game also contains the native asset-audit boot guard.
"""
import argparse
import hashlib
import json
import os
import re
import runpy
import shlex
import subprocess
import sys
from pathlib import Path
from elfmini import Elf
from oot_relink_plan import Plan, check_plan, track_toolchain
from oot_build_gates import SCHEMA as BUILD_SCHEMA, source_state, dependencies, sdk_state, validated_objects
from oot_object_reuse import toolchain_identity
from native_memory import inspect as inspect_memory
from oot_diagnostic import diagnostic_policy, linked_cart_id, matrix_binding
from native_local import dynamic, link_inputs, digest, require_local_executable, loader_probe

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
abi = runpy.run_path(str(HERE / "arm64-abi-check.py"))
fixups = runpy.run_path(str(HERE / "oot-arm64-fixups.py"))


def run(cmd, log, env=None):
    r = subprocess.run(cmd, text=True, capture_output=True, errors="replace", env=env)
    log.write_text(shlex.join(cmd) + "\n" + r.stdout + r.stderr)
    return r.returncode


def state_section(rel):
    if re.match(r"src/(boot/|libultra/|libu64/|libc/|makerom/)", rel):
        return False
    if rel == "src/buffers/gfxbuffers.c":
        return False
    return not re.match(r"src/code/(main|sched|irqmgr|padmgr|fault_n64|fault_gc\w*|audio_thread_manager|z_std_dma|stackcheck)\.c$", rel)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("oot", type=Path, nargs="?")
    p.add_argument("compiled", type=Path, nargs="?")
    p.add_argument("--out", type=Path)
    p.add_argument("--check-only", type=Path, metavar="RELINK_PLAN",
                   help="validate a recorded link's inputs; never run compiler or linker")
    p.add_argument("--native-assets", type=Path, help="private native asset pack; incomplete packs default to link probes")
    p.add_argument("--diagnostic", action="store_true", help="explicit isolated boot with outstanding semantic asset reviews")
    p.add_argument("--defer-wire", action="append", default=[], metavar="NAME", help="explicitly defer one whole retained wire segment in diagnostic mode")
    p.add_argument("--local-package",type=Path,help="pinned BananaOS native renderer package")
    p.add_argument("--sdk",type=Path,help="release SDK used for banana-local dynamic link")
    p.add_argument("--cc", default=os.environ.get("CC", "aarch64-linux-gnu-gcc"))
    p.add_argument("--objcopy", default=os.environ.get("OBJCOPY", "aarch64-linux-gnu-objcopy"))
    a = p.parse_args()
    if a.check_only:
        if any((a.oot, a.compiled, a.out, a.native_assets, a.local_package, a.sdk, a.diagnostic, a.defer_wire)):
            p.error("--check-only takes only the recorded plan")
        try:
            plan, issues = check_plan(a.check_only)
            for issue in issues:
                print(issue, file=sys.stderr)
            if issues:
                return 1
            print(f"Verified {len(plan['inputs'])} relink inputs; no compilation or linking.")
            return 0
        except (OSError, ValueError, KeyError, TypeError) as e:
            p.error(str(e))
    if (a.diagnostic and not a.native_assets) or (a.defer_wire and not a.diagnostic):
        p.error("--diagnostic requires --native-assets; --defer-wire requires --diagnostic")
    if not all((a.oot, a.compiled, a.out)):
        p.error("linking requires oot, compiled and --out")
    os.umask(0o077)
    oot, compiled, out = a.oot.resolve(), a.compiled.resolve(), a.out.resolve()
    rev = abi["revision"](oot)
    cc, objcopy = shlex.split(a.cc), shlex.split(a.objcopy)
    machine = abi["compiler"](cc)
    port = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True).strip()
    report = json.loads((compiled / "compile-report.json").read_text())
    if (report.get("decomp") != rev or report.get("port") != port or
        report.get("compiler_target") != machine or report.get("scope") != "all" or
        not report.get("runtime_boot_guard") or not report.get("static_fixup_lowering") or
        report.get("failures") or report.get("compiled") != report.get("total") or
        not report.get("total") or len(report["results"]) != report["total"]):
        p.error("complete successful private all-unit compile from this exact revision required")
    local=report["profile"]=="banana-local"
    if local != bool(a.local_package and a.sdk) or (not local and (a.local_package or a.sdk)):
        p.error("banana-local requires --local-package and --sdk, only for local profile")
    if local and report.get("graphics_transport")!="local":
        p.error("local profile must compile the local client")
    if any(out == x or out.is_relative_to(x) or x.is_relative_to(out) for x in (oot, compiled, ROOT, *[p.resolve() for p in (a.local_package,a.sdk) if p])):
        p.error("new link output must be separate from all inputs")
    try:
        inputs = report["build_inputs"]
        if report.get("build_inputs_schema") != BUILD_SCHEMA or inputs["compiler"] != toolchain_identity(cc) or not inputs["compiler"]:
            raise ValueError("compiler or build provenance differs from compile report")
        if inputs["sdk_provenance_sha256"] != sdk_state(a.sdk):
            raise ValueError("BananaOS SDK provenance differs from compile report")
        deps = Path(report["deps"]) if report.get("deps") else None
        if inputs["dependency_sha256"] != dependencies(deps):
            raise ValueError("native dependency inputs changed")
        roots = {key: Path(path) for key, path in inputs["checkouts"].items()}
        if roots.get("port") != ROOT or roots.get("decomp") != oot or set(roots) != set(inputs["sources"]):
            raise ValueError("source checkout inventory differs from compile report")
        for key, path in roots.items():
            if source_state(path) != inputs["sources"][key]:
                raise ValueError(f"source inputs changed since compilation: {key}")
        selected = list(validated_objects(compiled, report))
        if {row["kind"] for row, _ in selected} != {"game", "platform"}:
            raise ValueError("all-unit link requires game and platform object inventories only")
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as exc:
        p.error(str(exc))
    asset_dir = a.native_assets.resolve() if a.native_assets else None
    asset = None
    cart_id = 0
    diagnostic = None
    if asset_dir:
        if out == asset_dir or out.is_relative_to(asset_dir) or asset_dir.is_relative_to(out):
            p.error("link output must be separate from native assets")
        asset = json.loads((asset_dir / "asset-report.json").read_text())
        if (asset["port"] != port or asset["decomp"] != rev or
            hashlib.sha256((asset_dir / "oot64.cart").read_bytes()).hexdigest() != asset["cart_sha256"] or
            hashlib.sha256((asset_dir / "native-symbols.json").read_bytes()).hexdigest() != asset["symbols_sha256"]):
            p.error("native asset pack revision or checksum mismatch")
        if a.diagnostic:
            if not local:
                p.error("diagnostic boot is restricted to banana-local")
            try:
                diagnostic = diagnostic_policy(asset, a.defer_wire)
            except ValueError as exc:
                p.error(str(exc))
        if diagnostic is not None or (asset["coverage_complete"] and not asset["unresolved"] and asset["packed"]):
            cart_id = asset["cart_id"]
            if type(cart_id) is not int or not 0 < cart_id <= 0xffffffff:
                p.error("invalid native cart identity")
            # Independently validate the cart payload, not just its manifest.
            runpy.run_path(str(HERE/"oot-arm64-stage.py"))["verify_cart"](asset_dir/"oot64.cart",cart_id)
    if cart_id and (asset.get("source_states") != {k: inputs["sources"][k] for k in ("port", "decomp")}
                    or asset.get("compiler_identity") != inputs["compiler"]):
        p.error("reviewed cart and game objects do not share source/compiler provenance")
    if cart_id and any(state["modified"] for state in inputs["sources"].values()):
        p.error("commit local changes and regenerate verified reports before a device boot")
    out.mkdir(parents=True, exist_ok=False)
    objects = out / "objects"
    gen = out / "gen"
    logs = out / "logs"
    for d in (objects, gen, logs):
        d.mkdir()
    result = {"decomp": rev, "port": port, "compiler_target": machine, "profile": report["profile"],
              "linked": False, "booted": False, "runnable": False, "assets_certified": False,
              "renderer": report["renderer"], "native_platform": report.get("native_platform"),
              "native_cart_id": cart_id, "first_boot_eligible": False,
              "diagnostic_eligible": False, "diagnostic": diagnostic,
              "cart_sha256": asset["cart_sha256"] if asset else None,
              "asset_report_sha256": hashlib.sha256((asset_dir / "asset-report.json").read_bytes()).hexdigest() if asset else None}
    status = out / "link-report.json"
    plan = Plan(out / "relink-plan.json",
                {k: result[k] for k in ("port", "decomp", "compiler_target", "profile",
                                        "renderer", "native_platform", "native_cart_id", "cart_sha256", "diagnostic")})
    plan.data["checkouts"] = [{"role": "port", "path": str(ROOT), "revision": port},
                              {"role": "decomp", "path": str(oot), "revision": rev}]
    plan.data["build_sources"] = inputs["sources"]
    plan.data["build_checkouts"] = inputs["checkouts"]
    plan.data["invocation"] = [sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]]
    try:
        plan.track(compiled / "compile-report.json", "compile report")
        plan.track(compiled / "manifest.json", "ordered compile manifest")
        if report["profile"] in ("banana-local", "banana-zc"):
            launcher = HERE / ("oot-arm64-local-launch.sh" if local else "oot-zc-stage.sh")
            result["launcher_sha256"] = digest(launcher)
            plan.track(launcher, "launcher source", sha=result["launcher_sha256"])
        for name in ("oot-arm64-link.py", "oot_relink_plan.py", "oot_build_gates.py", "oot-ovl.py", "oot-genld.py",
                     "oot-arm64-fixups.py", "native_memory.py", "native_local.py", "elfmini.py", "oot_diagnostic.py", "oot-arm64-stage.py",
                     "oot-zc-sections.ld"):
            plan.track(HERE / name, "link tool or script")
        track_toolchain(plan, cc, objcopy)
        if asset_dir:
            plan.track(asset_dir / "asset-report.json", "asset report")
            plan.track(asset_dir / "oot64.cart", "private cart")
            plan.track(asset_dir / "native-symbols.json", "asset symbol table")
        game_files, linker_objects = [], []
        for item, src in selected:
            rel = item["source"]
            e = Elf(src)
            if hashlib.sha256(e.data).hexdigest() != item["sha256"]:
                raise ValueError(f"object changed while preparing link: {rel}")
            # Match oot-ovl.py's established flattened source names.
            name = rel.replace("/", "_")[:-2] + ".o" if item["kind"] == "game" else "host_" + rel.replace("/", "_")[:-2] + ".o"
            obj = objects / name
            if obj.exists():
                raise ValueError(f"duplicate object name: {name}")
            obj.write_bytes(e.data)
            plan.track(src, "compiled object: "+rel, sha=item["sha256"])
            linker_objects.append(str(obj))
            if item["kind"] == "game":
                game_files.append(rel)
                if state_section(rel):
                    names = {s.name for s in e.sections}
                    flags = []
                    for old,new in ((".data","game_data"),(".bss","game_bss")):
                        if old in names:
                            flags += ["--rename-section", f"{old}={new}"]
                    if flags and run(objcopy+flags+[str(obj)], logs/(name+".log")):
                        raise ValueError(f"objcopy failed: {rel}")
        plan.data["link_objects"] = linker_objects
        inv = out / "game_files.txt"
        inv.write_text("\n".join(game_files)+"\n")
        env = dict(os.environ, OBJCOPY=a.objcopy, LC_ALL="C")
        if run([sys.executable,str(HERE/"oot-ovl.py"),str(oot),str(objects),str(inv),str(gen)],
               logs/"overlay.log",env) or "AVISO oot-ovl.py" in (logs/"overlay.log").read_text():
            raise ValueError("native overlay range generation failed; inspect logs/overlay.log")
        # Overlay preparation rewrites section names in these copied objects.
        # Record the exact bytes that both linker invocations will consume.
        for obj in linker_objects:
            plan.track(Path(obj), "prepared link object")
        def compile_gen(name):
            src, obj = gen/(name+".c"), gen/(name+".o")
            if run(cc+["-O2","-fno-pie","-c",str(src),"-o",str(obj)],logs/(name+".log")):
                raise ValueError(f"generated source failed: {name}")
            return str(obj)
        overlay = compile_gen("port_ovl")
        (gen/"native_identity.c").write_text(f"const unsigned int port_native_cart_id = {cart_id}u;\n")
        identity = compile_gen("native_identity")
        flags = ([] if local else ["-static"])+["-no-pie","-Wl,-Ttext-segment=0x80400000",
                 "-Wl,--build-id=sha1","-Wl,-T,"+str(HERE/"oot-zc-sections.ld")]
        libs = ["-lm","-lpthread","-ldl","-lrt"]
        if report["profile"] == "banana-zc":
            deps = Path(report["deps"])
            libs = [str(deps/"lib/libdrm.a"),str(deps/"lib/libasound.a"),*libs]
        if local:
            library,firmware,search=link_inputs(a.sdk,a.local_package,report["renderer"])
            flags += search+["-Wl,--exclude-libs,ALL","-Wl,-z,now"]
            libs = [str(library),*map(str,firmware),*libs]
            result["local_library_sha256"]=digest(library)
            result["graphics_transport"]="local"
            plan.track(a.sdk / "provenance.txt", "BananaOS SDK provenance")
            plan.track(a.sdk / "rootfs/lib/ld-linux-aarch64.so.1", "BananaOS loader")
            for name in ("renderer-commit.txt", "SHA256SUMS"):
                plan.track(a.local_package / name, "renderer package metadata")
        for lib in libs:
            if not lib.startswith("-"):
                plan.track(lib, "explicit link library")
        for name in ("port_ovl", "native_identity"):
            plan.track(gen / (name + ".c"), "generated source")
            plan.track(gen / (name + ".o"), "generated object")
        raw = out / "native-raw.elf"
        first = cc+flags+["-o",str(raw),*linker_objects,overlay,identity,*libs]
        plan.command("discovery", first)
        plan.data["discovery_exit"] = run(first,logs/"link1.log",env)
        if raw.exists():
            raw.chmod(0o600)
            raw.unlink()
        if run([sys.executable,str(HERE/"oot-genld.py"),str(oot),str(gen),str(logs/"link1.log"),
                *([str(asset_dir/"native-symbols.json")] if asset_dir else [])],
               logs/"genld.log",env):
            raise ValueError("native symbol generation failed")
        data = compile_gen("port_data")
        second = cc+flags+["-o",str(raw),*linker_objects,overlay,data,identity,
                           str(gen/"oot-port-syms.ld"),*libs,"-Wl,-Map="+str(out/"native.map")]
        for name in ("port_data.c", "port_data.o", "oot-port-syms.ld"):
            plan.track(gen / name, "generated final linker input")
        plan.command("final", second)
        if run(second,logs/"link.log",env):
            raise ValueError("native final link failed; inspect logs/link.log")
        raw.chmod(0o600)
        result["linked"] = True
        if asset:
            matrix_binding(raw, asset)
        fixed = out/"native-link-probe.elf"
        result["resolved_static_gfx_words"] = fixups["patch_elf"](raw,fixed,allow_local=local)
        if result["resolved_static_gfx_words"] != report["static_fixups"]:
            fixed.unlink()
            raise ValueError("linked Gfx relocation count differs from compile inventory")
        if linked_cart_id(fixed) != cart_id:
            raise ValueError("final executable cart identity mismatch")
        result["native_memory"] = inspect_memory(fixed, allow_local=local)
        if not result["native_memory"]["fits"]:
            raise ValueError("final ELF static sections exceed guest window")
        needed, _ = dynamic(fixed)
        if needed and not local:
            raise ValueError("static profile has unexpected dynamic dependencies")
        result["dt_needed"] = needed
        result["elf_sha256"] = digest(fixed)
        notes = subprocess.check_output(["readelf", "-n", str(fixed)], text=True, env=env)
        ids = re.findall(r"Build ID: ([0-9a-f]{40})\b", notes)
        if len(ids) != 1:
            raise ValueError("missing or ambiguous GNU build ID in final ELF")
        result["build_id"] = ids[0]
        result["link_layout_verified"] = True
        if local:
            require_local_executable(fixed)
            runtime = loader_probe(fixed,a.sdk,library,logs/"loader.log")
            result["runtime_dependencies"] = {name: digest(path) for name, path in runtime.items()}
            for name,path in runtime.items():
                plan.track(path, "resolved runtime library: "+name, sha=result["runtime_dependencies"][name])
            result["local_loader_verified"] = True
        result["map_sha256"] = digest(out / "native.map")
        result["first_boot_eligible"] = bool(cart_id and diagnostic is None and report["profile"] in ("banana-zc","banana-local"))
        result["diagnostic_eligible"] = bool(cart_id and diagnostic is not None and local)
        plan.data["outputs"] = {"elf": str(fixed), "elf_sha256": result["elf_sha256"],
                                "build_id": result["build_id"], "map": str(out / "native.map"),
                                "map_sha256": result["map_sha256"]}
        plan.data["status"] = "verified"
        print("Private diagnostic boot candidate; outstanding reviews retained." if result["diagnostic_eligible"] else
              "Private first-boot candidate; stage separately." if result["first_boot_eligible"] else
              "AArch64 link/layout probe completed; incomplete asset review, DO NOT launch.")
        return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        result["error"] = str(e)
        plan.data["status"] = "failed"
        plan.data["error"] = str(e)
        print(f"Native link gate: {e}",file=sys.stderr)
        return 1
    finally:
        for file in out.glob("*.elf"):
            file.chmod(0o600)
        status.write_text(json.dumps(result,indent=2)+"\n")
        plan.write()


if __name__ == "__main__":
    sys.exit(main())
