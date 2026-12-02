#!/usr/bin/env python3
"""ROM-free actual compiler CLI fixture: unchanged, header change and corrupted object."""
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
UNITS = ("cached", "changed", "damaged")


def command(*args, log=None):
    subprocess.run([str(a) for a in args], stdout=log, stderr=subprocess.STDOUT if log else None, check=True)


def main(donor, cc, nm):
    with tempfile.TemporaryDirectory(prefix="oot-object-reuse-") as folder:
        scratch = Path(folder)
        clone = scratch / "donor"
        cli = scratch / "port"
        # No reference ROM, game obj, generated input or existing output needed.
        command("git", "-c", "advice.detachedHead=false", "clone", "-q", "--shared", donor, clone)
        command("git", "clone", "-q", "--shared", ROOT, cli)
        inputs = clone / "extracted/ntsc-1.1/assets/cache_fixture"
        inventory = clone / "build/ntsc-1.1/assets/cache_fixture"
        inputs.mkdir(parents=True)
        inventory.mkdir(parents=True)
        for i, name in enumerate(UNITS):
            (inventory / (name + ".o")).touch()  # reference inventory marker only
            (inputs / (name + ".c")).write_text(
                '#include "changed.h"\nconst int changed = VALUE;\n' if name == "changed"
                else f"const int {name} = {i};\n")
        (inputs / "changed.h").write_text("#define VALUE 11\n")

        def compile_assets(label, prior=None):
            out = scratch / label
            args = ("--reuse-objects", prior) if prior else ()
            log = scratch / (label + ".log")
            try:
                with log.open("w") as f:
                    command(sys.executable, cli / "tools/oot-arm64-compile.py", clone,
                            "--scope", "assets", "--out", out, "--cc", cc, "--nm", nm, *args, log=f)
            except subprocess.CalledProcessError:
                print(log.read_text()[-4000:], file=sys.stderr)
                raise
            report = json.loads((out / "compile-report.json").read_text())
            assert report["compiled"] == report["total"] == 3 and not report["failures"]
            return out, report, {Path(it["source"]).stem: it for it in report["results"]}

        old, before, first = compile_assets("first")
        assert all(r.get("input_sha256") for r in first.values())
        (old / first["damaged"]["object"]).write_bytes(b"corrupted old object")
        (inputs / "changed.h").write_text("#define VALUE 22\n")
        command("git", "-C", cli, "-c", "user.name=Cache Fixture",
                "-c", "user.email=fixture@example.invalid", "commit", "-q", "--allow-empty", "-m", "test revision")

        new, after, second = compile_assets("second", old)
        assert before["port"] != after["port"] and after["reused_objects"] == 1
        assert second["cached"]["compiled_at_port"] == before["port"]
        assert second["cached"]["reused_from_port"] == before["port"]
        assert second["cached"]["sha256"] == first["cached"]["sha256"]
        assert second["changed"]["input_sha256"] != first["changed"]["input_sha256"]
        assert second["changed"]["sha256"] != first["changed"]["sha256"]
        assert "reused_from_port" not in second["damaged"]
        assert (old / first["damaged"]["object"]).read_bytes() == b"corrupted old object"
        assert (new / second["damaged"]["object"]).read_bytes().startswith(b"\x7fELF")

        _, next_report, third = compile_assets("third", new)
        assert next_report["reused_objects"] == 3
        assert third["cached"]["compiled_at_port"] == before["port"]
        assert third["cached"]["reused_from_port"] == after["port"]
        assert all(not list(w.rglob("*.i")) for w in (old, new))
    print("AArch64 per-unit reuse: true cross-commit match, changed header invalidation, tamper fallback, provenance chain passed")


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit(f"usage: {sys.argv[0]} prepared-pinned-donor /path/to/aarch64-linux-gcc [nm]")
    donor, cc = sys.argv[1:3]
    main(Path(donor).resolve(), cc, sys.argv[3] if len(sys.argv) == 4 else shlex.split(cc)[0].removesuffix("gcc") + "nm")
