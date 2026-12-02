#!/usr/bin/env python3
"""Build the complete private OoT fidelity candidate with its pinned GLES library.

Inputs are existing local reference/SDK paths, not downloads. Keep the
renderer package and the game output in separate fresh sibling directories.
Use the existing strict build/loader/asset gates and verified reuse paths.
"""
import argparse
from pathlib import Path
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
COMPILE = runpy.run_path(str(HERE / "oot-arm64-compile.py"))
BUILD = runpy.run_path(str(HERE / "oot-arm64-build.py"))
PIN = COMPILE["LOCAL_RENDERER_PIN"]
MIYOO = "2a7f3799fc56d76db6587f0770b2585de25bf8a5"


def call(script, *args):
    subprocess.run([sys.executable, str(HERE / script), *map(str, args)], check=True)


def isolated(out, inputs):
    return not out.exists() and not any(
        out == p or out.is_relative_to(p) or p.is_relative_to(out) for p in inputs
    )


def game_args(a, library):
    args = [a.oot, "--profile", "banana-local", "--native-clean", "--diagnostic",
            "--renderer-source", a.renderer_source, "--sdk", a.sdk,
            "--deps", a.deps, "--rom", a.rom, "--base-cart", a.base_cart,
            "--audio", a.audio, "--local-package", library, "--out", a.out,
            "--jobs", a.jobs]
    if a.reuse_from:
        args += ["--reuse-asset-inputs", a.reuse_from / "asset-objects",
                 "--reuse-game-inputs", a.reuse_from / "game-objects",
                 "--reuse-cart", a.reuse_from / "native-cart"]
    return args


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("oot", "renderer-source", "miyoo", "sdk", "deps",
                 "rom", "base-cart", "audio", "out"):
        p.add_argument("--" + name, required=True, type=Path)
    p.add_argument("--reuse-from", type=Path,
                   help="complete previous private native build, not installed port")
    p.add_argument("--local-package", type=Path,
                   help="existing verified renderer package at the new exact pin")
    p.add_argument("--jobs", type=int, default=6)
    a = p.parse_args()
    if not 1 <= a.jobs <= 32:
        p.error("--jobs must be 1..32")
    for key, value in vars(a).items():
        if isinstance(value, Path):
            setattr(a, key, value.resolve())
    BUILD["clean_revision"](ROOT)
    BUILD["clean_revision"](a.oot, COMPILE["PIN"])
    BUILD["clean_revision"](a.renderer_source, PIN)
    BUILD["clean_revision"](a.miyoo, MIYOO)
    inputs = [ROOT, a.oot, a.renderer_source, a.miyoo, a.sdk, a.deps,
              a.rom, a.base_cart, a.audio]
    if a.reuse_from:
        inputs.append(a.reuse_from)
        for name in ("asset-objects", "game-objects", "native-cart"):
            if not (a.reuse_from / name).is_dir():
                p.error("reuse requires previous build directory: missing " + name)
    if a.local_package:
        inputs.append(a.local_package)
    if not isolated(a.out, inputs):
        p.error("game output must be new and isolated from all inputs")
    library = a.local_package
    if library is None:
        renderer_out = a.out.with_name(a.out.name + "-renderer")
        if not isolated(renderer_out, [*inputs, a.out]):
            p.error("renderer output must be new and isolated from all inputs")
        call("oot-arm64-local-package.py", "--renderer-source", a.renderer_source,
             "--donor", a.miyoo, "--sdk", a.sdk, "--out", renderer_out,
             "--jobs", a.jobs)
        library = renderer_out / "package"
    args = game_args(a, library)
    call("oot-arm64-build.py", *args, "--check-only")
    call("oot-arm64-build.py", *args)
    package = a.out / "ZeldaOoT-ZC-ARM64-diagnostic-local"
    call("oot-arm64-stage.py", "--verify-package", package)
    print("Verified complete OoT diagnostic port:", package, flush=True)
    print("Gameplay fidelity and pending asset reviews require device evidence.", flush=True)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print("OoT fidelity build:", exc, file=sys.stderr)
        sys.exit(1)
