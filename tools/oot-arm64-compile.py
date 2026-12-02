#!/usr/bin/env python3
"""Compile-only AArch64 bring-up of the real game and host runtime.

Uses the same pinned, locally prepared decomp as the ARM32 port. Creates a
new isolated output directory; never links/runs a game or packages ROM data.
A successful object build does NOT certify ROM asset layout compatibility.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import hashlib
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

from oot_build_gates import SCHEMA as BUILD_SCHEMA, source_state, dependencies, sdk_state
from oot_object_reuse import check_object, digest
from oot_object_reuse import (SCHEMA as REUSE_SCHEMA, Previous, input_identity,
                              toolchain_identity)
# File is deliberately a script (hyphens); share its compiler flags/helpers
# without importing or executing its CLI.
import runpy
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
abi = runpy.run_path(str(HERE / "arm64-abi-check.py"))
fixups = runpy.run_path(str(HERE / "oot-arm64-fixups.py"))
PIN, DEFS = abi["PIN"], abi["DEFS"]
RENDERER_PIN = "4a051de2ea8c2f2264a80e2593277300a9862b10"
LOCAL_RENDERER_PIN = "645d365b8898b5e25acfa252553f576fd39b0ef1"
DEVICE_PROFILES = ("banana-zc", "banana-local")
def renderer_pin(profile):
    return LOCAL_RENDERER_PIN if profile == "banana-local" else RENDERER_PIN
# Keep menu platform and ZC transport/worker pins independent. Updating one
# must not silently change the other's protocol or renderer evidence.
PLATFORM_PIN = "000e5008b12599a16f1f6acb495d87e4c48531e7"
PLATFORM_FILES = ("ports/common/rgds_menu.h", "ports/common/rgds_menu.c")
LOCAL_PLATFORM_FILES = (*PLATFORM_FILES, "ports/common/rgds_memory.h", "ports/common/rgds_memory.c")

EXCLUDED = re.compile(
    r"^src/(n64dd|libleo|gcc_fix|libgcc|libc)/|^src/libultra/(os|io|bb)/|"
    r"^src/libultra/libc/(string|ldiv)\.c$|fault_gc|__osMalloc_gc|"
    r"^src/boot/(build|driverominit)\.c$|^src/audio/internal/os\.c$|"
    r"^src/libc64/sprintf\.c$|^src/libu64/(loadfragment2_n64|loadfragment2_gc|load_gc|relocation_gc)\.c$"
)
VI_TABLE = re.compile(r"^src/libultra/io/(vimode|vitbl)")
ERROR = re.compile(r"(?:fatal )?error:\s*(.*)")


def game_files(oot):
    build = oot / "build" / "ntsc-1.1"
    if not (build / "src").is_dir():
        raise SystemExit("prepare the local ntsc-1.1 reference build first")
    candidates = sorted(
        p.relative_to(build).with_suffix(".c").as_posix()
        for p in (build / "src").rglob("*.o")
    )
    selected = [p for p in candidates
                if (oot / p).is_file() and (not EXCLUDED.search(p) or VI_TABLE.search(p))]
    if not selected:
        raise SystemExit("no reference game object list; do not guess source inventory")
    return selected


def category(log):
    low = log.lower()
    if "initializer element is not constant" in low or "initializer is not a compile-time constant" in low:
        return "static-pointer-or-constant"
    if "no such file or directory" in low or "file not found" in low:
        return "missing-header-or-generated-input"
    if "incompatible pointer" in low or "conflicting types" in low:
        return "host-guest-type"
    if "static assertion" in low or "size of array" in low:
        return "layout"
    if "unknown register" in low or "unknown mnemonic" in low or "impossible constraint" in low:
        return "architecture-assembly"
    return "other"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("oot", type=Path, help="local prepared zeldaret/oot")
    p.add_argument("--out", type=Path, required=True, help="new private directory outside the checkout")
    p.add_argument("--cc", default=os.environ.get("CC", "aarch64-linux-gnu-gcc"))
    p.add_argument("--nm", default=os.environ.get("NM", "aarch64-linux-gnu-nm"))
    p.add_argument("--jobs", type=int, default=min(6, os.cpu_count() or 1))
    p.add_argument("--scope", choices=("all", "game", "platform", "assets"), default="all")
    p.add_argument("--no-static-fixups", action="store_true", help="diagnose original LP64 initializer errors")
    p.add_argument("--asset-limit", type=int, default=0, help="optional bounded asset audit, 0=all")
    p.add_argument("--rom-free-platform", action="store_true", help="compile all actual native platform units without a reference ROM or static archives")
    p.add_argument("--profile", choices=("headless", *DEVICE_PROFILES), default="headless")
    p.add_argument("--renderer-source", type=Path)
    p.add_argument("--platform-source", type=Path, help="pinned RGDS64 native-portability checkout for common menu input")
    p.add_argument("--reuse-objects", type=Path, help="try individual verified game/asset objects from this private compile")
    p.add_argument("--deps", type=Path, help="AArch64 static DRM/ALSA dependency prefix")
    p.add_argument("--sdk", type=Path, help="BananaOS SDK provenance for a linkable local build")
    a = p.parse_args()
    if not 1 <= a.jobs <= 32:
        p.error("--jobs must be 1..32")
    if a.asset_limit < 0:
        p.error("--asset-limit cannot be negative")
    if a.rom_free_platform and (a.scope!="platform" or a.profile not in DEVICE_PROFILES):
        p.error("--rom-free-platform requires --scope platform and a BananaOS profile")
    os.umask(0o077)
    oot, out = a.oot.resolve(), a.out.resolve()
    renderer = deps = platform = None
    local = a.profile == "banana-local"
    expected_renderer = renderer_pin(a.profile)
    expected_platform = LOCAL_RENDERER_PIN if local else PLATFORM_PIN
    if local:
        if not a.renderer_source:
            p.error("banana-local requires pinned native renderer checkout")
        if a.platform_source and a.platform_source.resolve()!=a.renderer_source.resolve():
            p.error("local renderer and common platform must be the same checkout")
        a.platform_source = a.renderer_source
    if a.platform_source:
        if a.profile not in DEVICE_PROFILES or a.scope not in ("all", "platform"):
            p.error("--platform-source requires a BananaOS profile and native platform compilation")
        platform = a.platform_source.resolve()
        def git_platform(*args):
            return subprocess.check_output(["git", "-C", str(platform), *args], text=True).strip()
        if git_platform("rev-parse", "HEAD") != expected_platform:
            p.error(f"expected common platform {expected_platform}")
        platform_files=LOCAL_PLATFORM_FILES if local else PLATFORM_FILES
        if git_platform("status", "--porcelain", "--", *platform_files):
            p.error("use the unmodified pinned common platform files")
        if not all((platform / name).is_file() for name in platform_files):
            p.error("common platform sources missing from checkout")
        if out == platform or out.is_relative_to(platform):
            p.error("output must be outside the common platform source tree")
    if a.profile in DEVICE_PROFILES:
        if not a.renderer_source or not a.deps:
            p.error("BananaOS profiles require --renderer-source and AArch64 --deps")
        renderer, deps = a.renderer_source.resolve(), a.deps.resolve()
        rev_renderer = subprocess.run(["git", "-C", str(renderer), "rev-parse", "HEAD"],
                                      check=True, text=True, capture_output=True).stdout.strip()
        if rev_renderer != expected_renderer:
            p.error(f"expected renderer {expected_renderer}, got {rev_renderer}")
        headers=("include/xf86drm.h", "include/libdrm/drm.h", "include/alsa/asoundlib.h")
        archives=() if a.rom_free_platform or local else ("lib/libdrm.a", "lib/libasound.a")
        for rel in (*headers,*archives):
            if not (deps / rel).is_file():
                p.error(f"missing native dependency: {rel}")
        if out == renderer or out.is_relative_to(renderer) or out == deps or out.is_relative_to(deps):
            p.error("output must be outside renderer/dependency trees")
    rev = abi["revision"](oot)
    cc = shlex.split(a.cc)
    machine = abi["compiler"](cc)
    if out == oot or out.is_relative_to(oot) or out == ROOT or out.is_relative_to(ROOT):
        p.error("output must be outside both source checkouts")
    prior_path = a.reuse_objects.resolve(strict=True) if a.reuse_objects else None
    if prior_path and (out == prior_path or out.is_relative_to(prior_path) or prior_path.is_relative_to(out)):
        p.error("output and prior compile directories must be separate")
    if prior_path and (a.scope not in ("all", "game", "assets") or a.no_static_fixups):
        p.error("--reuse-objects requires game/asset compilation with static fixups")
    prior = Previous(prior_path)
    toolchain = toolchain_identity(cc)
    sdk = a.sdk.resolve(strict=True) if a.sdk else None
    if local and a.scope == "all" and sdk is None:
        p.error("banana-local all-unit compilation requires --sdk")
    if a.scope == "all" and not toolchain:
        p.error("all-unit compilation requires a fingerprintable direct AArch64 GCC")
    sources_before = {"port": source_state(ROOT), "decomp": source_state(oot)}
    if renderer:
        sources_before["renderer"] = source_state(renderer)
    if platform and platform != renderer:
        sources_before["platform"] = source_state(platform)
    deps_before, sdk_before = dependencies(deps), sdk_state(sdk)
    games = game_files(oot) if a.scope in ("all", "game") else []
    out.mkdir(parents=True, exist_ok=False)
    tree = out / "tree"
    logs = out / "logs"
    objs = out / "objects"
    logs.mkdir()
    objs.mkdir()
    # ABI test first, in an independent private header copy.
    subprocess.run([sys.executable, str(HERE / "arm64-abi-check.py"), str(oot),
                    "--cc", a.cc, "--nm", a.nm, "--report", str(out / "abi.json")],
                   check=True)
    # The established endian/game patches run only on generated source copies.
    subprocess.run([sys.executable, str(HERE / "oot-patch.py"), str(oot), str(tree)], check=True)
    if a.profile in DEVICE_PROFILES:
        subprocess.run([sys.executable, str(HERE / "oot-zc-patch.py"), str(oot), str(tree)], check=True)
        if local:
            subprocess.run([sys.executable, str(HERE / "oot-depth-callback.py"), str(tree)], check=True)
    subprocess.run([sys.executable, str(HERE / "oot-arm64-patch.py"), str(tree / "include")], check=True)
    subprocess.run([sys.executable, str(HERE / "oot-arm64-audio.py"), str(oot), str(tree)], check=True)
    subprocess.run([sys.executable, str(HERE / "oot-arm64-audio-dma.py"), str(tree)], check=True)
    subprocess.run([sys.executable, str(HERE / "oot-arm64-asset-patch.py"), str(oot), str(tree)], check=True)
    runpy.run_path(str(HERE / "oot-arm64-arena.py"))["apply"](oot, tree)
    tasks = []
    asset_source_missing = []
    build = oot / "build" / "ntsc-1.1"
    if a.scope in ("all", "game"):
        for rel in games:
            source = tree / rel if (tree / rel).is_file() else oot / rel
            flags = [
                "-std=gnu90", "-nostdinc", "-fno-builtin", "-fwrapv", "-fno-common",
                "-funsigned-char", *DEFS,
                "-I" + str(tree), "-I" + str(tree / "include"), "-I" + str(tree / "include" / "libc"),
                "-I" + str(build), "-I" + str(oot), "-I" + str(oot / "extracted" / "ntsc-1.1"),
                "-I" + str((oot / rel).parent), "-I" + str(ROOT / "port" / "audio"), "-I" + str(ROOT / "port"),
            ]
            tasks.append(("game", rel, source, flags, oot))
    if a.scope == "assets":
        extracted = oot / "extracted" / "ntsc-1.1"
        asset_sources = []
        for obj in sorted((build / "assets").rglob("*.o")):
            rel = obj.relative_to(build).with_suffix(".c").as_posix()
            if rel.startswith("assets/audio/soundfonts/"):
                continue  # pointer-bearing soundfont format is a separate wire decoder
            source = next((root / rel for root in (extracted, oot, build)
                           if (root / rel).is_file()), None)
            if source is not None:
                asset_sources.append((rel, source))
            else:
                asset_source_missing.append(rel)
        if not asset_sources:
            raise SystemExit("no reference/extracted asset sources for ABI audit")
        if a.asset_limit:
            asset_sources = asset_sources[:a.asset_limit]
        for rel, source in asset_sources:
            defs = list(DEFS)
            if rel.startswith("assets/misc/z_select_static/"):
                defs = [x for x in defs if x != "-DF3DEX_GBI_2"] + ["-DF3DEX_GBI"]
            flags = ["-std=gnu90", "-nostdinc", "-fno-builtin", "-fwrapv", "-fno-common",
                     "-funsigned-char", "-O0", "-fno-toplevel-reorder", "-fno-zero-initialized-in-bss",
                     "-fno-section-anchors", *defs,
                     "-I" + str(tree), "-I" + str(tree / "include"), "-I" + str(tree / "include/libc"),
                     "-I" + str(build), "-I" + str(oot), "-I" + str(extracted),
                     "-I" + str(source.parent)]
            # Compile the C file inside the patched tree, not beside the
            # unpatched extracted textures. Quoted sibling includes then
            # prefer the endian-correct generated copies, with the original
            # source directory still available for untouched headers.
            generated = tree / rel
            generated.parent.mkdir(parents=True, exist_ok=True)
            if not generated.exists():
                import shutil
                shutil.copyfile(source, generated)
            tasks.append(("assets", rel, generated, flags, oot))
    if a.scope in ("all", "platform"):
        # Preserve the original host/game header precedence. AArch64 must
        # never receive ARMv7 -marm/-mfpu/-mfloat-abi flags or assembly.
        patterns = ["platform/*.c", "port/*.c", "port/gfx/*.c", "port/audio/*.c"]
        device_flags = []
        if a.profile in DEVICE_PROFILES:
            patterns += ["port/miyoo/*.c", "port/rgds/*.c"]
            device_flags = ["-DTARGET_MIYOO", "-DTARGET_RGDS", "-DTARGET_RGDS_ZC",
                            "-I" + str(deps / "include"), "-I" + str(deps / "include/libdrm"),
                            "-I" + str(renderer / "include")]
        sources = [(p.relative_to(ROOT).as_posix(), p) for pattern in patterns for p in sorted(ROOT.glob(pattern))]
        if renderer:
            if local:
                # Pose records are local synchronous calls, not IPC.
                # Never link the old worker/compatibility client.
                sources=[(rel,path) for rel,path in sources
                         if rel!="port/rgds/zero_copy.c"]
                device_flags += ["-DTARGET_RGDS_LOCAL"]
            else:
                sources=[(rel,path) for rel,path in sources if rel!="port/rgds/native_runtime.c"]
                sources.append(("renderer/adapters/oot/zc_client.c",renderer/"adapters/oot/zc_client.c"))
        if platform:
            device_flags += ["-DOOT_RGDS_SHARED_PLATFORM", "-I" + str(platform / "ports/common")]
            sources.append(("native-platform/rgds_menu.c", platform / PLATFORM_FILES[1]))
            if local:
                sources.append(("native-platform/rgds_memory.c",platform/"ports/common/rgds_memory.c"))
        for rel, source in sources:
            flags = ["-std=gnu99", "-D_LANGUAGE_C", "-DF3DEX_GBI_2",
                     "-DTARGET_RGDS_NATIVE_AUDIT", "-U__ARM_NEON", "-U__ARM_NEON__", "-ffp-contract=off",
                     *device_flags, "-I" + str(ROOT / "platform"), "-I" + str(ROOT / "port"),
                     "-idirafter", str(tree / "include")]
            tasks.append(("platform", rel, source, flags, ROOT))
    common = ["-O2", "-mcpu=cortex-a55", "-fno-strict-aliasing", "-fno-pie"]
    manifest = [{"kind": k, "source": rel, "flags": common + flags,
                 "source_sha256": digest(source)} for k, rel, source, flags, _ in tasks]
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")

    def compile_one(task):
        kind, rel, source, flags, cwd = task
        obj = (objs / kind / rel).with_suffix(".o")
        log = (logs / kind / rel).with_suffix(".log")
        obj.parent.mkdir(parents=True, exist_ok=True)
        log.parent.mkdir(parents=True, exist_ok=True)
        result = {"kind": kind, "source": rel, "ok": False, "log": str(log.relative_to(out))}
        compiler_input = source
        if kind in ("game", "assets") and a.no_static_fixups:
            flags = [*flags, "-DOOT_ARM64_RAW_INITIALIZERS"]
        result["compile_flags"] = common + flags
        record_count = 0
        if kind in ("game", "assets") and not a.no_static_fixups:
            # The compiler resolves full-width relocations in generated
            # records. Unknown static initializer shapes fail explicitly.
            pre = cc + common + flags + ["-DOOT_ARM64_STATIC_FIXUPS", "-E", "-P", str(source)]
            pp = subprocess.run(pre, cwd=cwd, capture_output=True, text=True, errors="replace")
            if pp.returncode:
                log.write_text(shlex.join(pre) + "\n" + pp.stderr)
                result.update(category=category(pp.stderr), first_error=pp.stderr[-500:])
                return result
            try:
                lowered, record_count = fixups["lower"](pp.stdout)
            except ValueError as e:
                log.write_text(shlex.join(pre) + "\n" + str(e) + "\n")
                result.update(category="static-fixup-shape", first_error=str(e))
                return result
            # Keep preprocessed game sources private. A per-unit temporary
            # prevents huge duplicate extracted trees and stale inputs.
            lowered_bytes = lowered.encode()
            result["preprocessed_sha256"] = hashlib.sha256(lowered_bytes).hexdigest()
            key = input_identity(lowered_bytes, common + flags, toolchain, kind, rel)
            if key is not None:
                result["input_sha256"] = key
            reused = prior.copy(obj, kind, rel, key, record_count)
            if reused:
                reused_sha, origin = reused
                log.write_text(shlex.join(pre) + "\nReused matching AArch64 object from " + prior.port + "\n")
                result.update(ok=True, object=str(obj.relative_to(out)), sha256=reused_sha,
                              static_fixups=record_count, reused_from_port=prior.port,
                              compiled_at_port=origin)
                return result
            compiler_input = obj.with_suffix(".i")
            compiler_input.write_bytes(lowered_bytes)
        cmd = cc + common + flags + ["-c", str(compiler_input), "-o", str(obj)]
        proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, errors="replace")
        if compiler_input != source:
            compiler_input.unlink()
        msg = proc.stdout + proc.stderr
        log.write_text(shlex.join(cmd) + "\n" + msg)
        result["static_fixups"] = record_count
        if proc.returncode == 0:
            try:
                result["sha256"] = check_object(obj)
                result["ok"] = True
                result["object"] = str(obj.relative_to(out))
            except (OSError, ValueError) as e:
                result.update(category="invalid-object", first_error=str(e))
        else:
            match = ERROR.search(msg)
            result.update(category=category(msg), first_error=match[1] if match else msg[-500:])
        return result

    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        results = list(pool.map(compile_one, tasks))
    groups = {}
    for result in results:
        if not result["ok"]:
            key = result["category"]
            groups[key] = groups.get(key, 0) + 1
    roots = {"port": ROOT, "decomp": oot}
    if renderer:
        roots["renderer"] = renderer
    if platform and platform != renderer:
        roots["platform"] = platform
    source_paths = {k: str(v) for k, v in roots.items()}
    if (any(source_state(path) != sources_before[key] for key, path in roots.items()) or
        any(digest(source) != row["source_sha256"] for (_, _, source, _, _), row in zip(tasks, manifest)) or
        dependencies(deps) != deps_before or sdk_state(sdk) != sdk_before or
        toolchain_identity(cc) != toolchain):
        groups["build-inputs-changed"] = 1
    report = {
        "decomp": rev, "port": sources_before["port"]["revision"],
        "build_inputs_schema": BUILD_SCHEMA,
        "build_inputs": {"sources": sources_before, "checkouts": source_paths, "compiler": toolchain,
                         "sdk_provenance_sha256": sdk_before, "dependency_sha256": deps_before},
        "manifest_sha256": digest(out / "manifest.json"),
        "compiler_target": machine, "scope": a.scope, "profile": a.profile,
        "rom_free_platform": a.rom_free_platform,
        "asset_limit": a.asset_limit,
        "asset_source_missing": asset_source_missing,
        "renderer": expected_renderer if renderer else None,
        "native_platform": expected_platform if platform else None,
        "graphics_transport": "local" if local else "worker" if renderer else "none",
        "deps": str(deps) if deps else None,
        "static_fixup_lowering": not a.no_static_fixups,
        "static_fixups": sum(r.get("static_fixups", 0) for r in results),
        "seconds": round(time.monotonic() - start, 2),
        "compiled": sum(r["ok"] for r in results), "total": len(results),
        "per_unit_reuse_schema": REUSE_SCHEMA,
        "reused_objects": sum("reused_from_port" in r for r in results),
        "failures": groups, "results": results,
        "linked": False, "booted": False, "rgds64_integrated": False,
        "runtime_boot_guard": True,
    }
    (out / "compile-report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"AArch64 objects: {report['compiled']}/{report['total']}; failures={groups}")
    if prior_path:
        print(f"Verified unchanged objects reused: {report['reused_objects']}")
    print(f"Local report: {out / 'compile-report.json'}")
    print("No game link/boot attempted. ROM/asset ABI gate remains.")
    return int(bool(groups))


if __name__ == "__main__":
    sys.exit(main())
