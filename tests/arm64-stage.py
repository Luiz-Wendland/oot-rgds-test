#!/usr/bin/env python3
"""ROM-free package gate regression with a tiny synthetic AArch64 ELF."""
import errno
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
STAGE = ROOT / "tools/oot-arm64-stage.py"
MARKER = ".rgds64-zc-session"


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def json_file(path, content):
    path.write_text(json.dumps(content, indent=2))


def run(*args, expected=None):
    result = subprocess.run([sys.executable, str(STAGE), *map(str, args)], text=True, capture_output=True)
    if expected:
        assert result.returncode and expected in result.stderr, result
    else:
        assert not result.returncode, result


with tempfile.TemporaryDirectory() as td:
    p = Path(td)
    linked, assets, renderer = (p / sub for sub in ("linked", "assets", "renderer"))
    for d in (linked, assets, renderer):
        d.mkdir()
    elf = linked / "native-link-probe.elf"
    cc = shlex.split(os.getenv("CC", "aarch64-linux-gnu-gcc"))
    subprocess.run([*cc, "-x", "c", "-static", "-no-pie", "-Wl,--build-id=sha1", "-o", str(elf), "-"],
                   input="int main(void) { return 0; }\n", text=True, check=True)
    build_id = re.findall(r"Build ID: ([0-9a-f]{40})\b",
                          subprocess.check_output(["readelf", "-n", str(elf)], text=True))[0]
    audio, worker = p / "audio", renderer / "rgds64-oot-zc"
    for d in (audio, worker):
        shutil.copyfile(elf, d)
    (renderer / "renderer-commit.txt").write_text("synthetic renderer\n")
    (renderer / "SHA256SUMS").write_text(f"{digest(worker)} rgds64-oot-zc\n")
    cart = assets / "oot64.cart"
    payload = b"SYNTHETIC, NOT A GAME CART." * 8
    identity = zlib.crc32(payload)
    cart_content = payload + struct.pack("<16sIIII", b"OOT64-CART-v1", 1, len(payload)+32, identity, 0)
    cart.write_bytes(cart_content)
    asset_report = assets / "asset-report.json"
    pack = {"coverage_complete": True, "unresolved": [], "cart_id": identity,
            "port": "synthetic", "decomp": "synthetic decomp", "cart_sha256": digest(cart)}
    json_file(asset_report, pack)
    receipt = {
        "profile": "banana-zc", "first_boot_eligible": True, "link_layout_verified": True,
        "native_cart_id": identity, "port": pack["port"], "decomp": pack["decomp"],
        "renderer": "synthetic renderer", "asset_report_sha256": digest(asset_report),
        "cart_sha256": digest(cart), "elf_sha256": digest(elf), "build_id": build_id,
        "launcher_sha256": digest(ROOT / "tools/oot-zc-stage.sh"),
    }
    link_report = linked / "link-report.json"
    dest = p / "ZeldaOoT-ZC-ARM64-synthetic"

    def stage(expected=None):
        run(linked, assets, worker, dest, "--audio", audio, expected=expected)
        if expected and expected != "stage destination already exists":
            assert not dest.exists() and not list(p.glob(".oot-stage-*"))

    json_file(link_report, dict(receipt, first_boot_eligible=False))
    stage("incomplete/mismatched private link or assets")
    json_file(link_report, dict(receipt, launcher_sha256="0" * 64))
    stage("launcher source differs")
    json_file(link_report, dict(receipt, build_id="0" * 40))
    stage("does not match executable build ID")
    json_file(link_report, receipt)
    cart.write_bytes(b"!" + cart_content[1:])
    stage("incomplete/mismatched private link or assets")
    # Even if both input manifests claim the corrupt bytes, the game would
    # reject the payload, so staging must independently reject its CRC.
    json_file(asset_report, dict(pack, cart_sha256=digest(cart)))
    json_file(link_report, dict(receipt, cart_sha256=digest(cart), asset_report_sha256=digest(asset_report)))
    stage("native cart payload CRC mismatch")
    cart.write_bytes(cart_content)
    json_file(asset_report, pack)
    json_file(link_report, receipt)

    dest.mkdir()
    existing = dest / "existing-install"
    existing.write_text("untouched")
    stage("stage destination already exists")
    assert list(dest.iterdir()) == [existing] and existing.read_text() == "untouched"
    existing.unlink()
    dest.rmdir()
    dest.symlink_to(p / "nonexistent", target_is_directory=True)
    stage("stage destination already exists")
    dest.unlink()

    stage()
    run("--verify-package", dest)
    snapshot = json.loads((dest / "native-provenance.json").read_text())
    assert snapshot["build_id"] == build_id and snapshot["cart_id"] == identity
    assert snapshot["sha256"][MARKER] == digest(dest / MARKER)
    subprocess.run(["sh", "-n", str(dest / "launch-zc.sh")], check=True)
    save = dest / "saves-zc" / "not-a-real-save"
    save.write_text("preserve me")
    run("--verify-package", dest)
    f = dest / "launch-zc.sh"
    f.write_bytes(f.read_bytes() + b"\n# altered\n")
    run("--verify-package", dest, expected="staged file checksum mismatch: launch-zc.sh")
    assert save.read_text() == "preserve me"
    print("ARM64 stage: rejected probe, wrong launcher/build ID, changed cart/CRC, existing destination and tampered package")

    # A synthetic renderer with the real export/SONAME contract exercises the
    # primary worker-free BananaOS staging path without needing SDL or ROMs.
    sys.path.insert(0, str(ROOT / "tools"))
    from native_local import EXPORTS, SONAME, loader_probe
    publish = runpy.run_path(str(STAGE))["publish"]
    source, occupied = p / "staging-complete", p / "created-concurrently"
    source.mkdir()
    occupied.mkdir()
    try:
        publish(source, occupied)
    except OSError as exc:
        assert exc.errno == errno.EEXIST, exc
    else:
        raise AssertionError("atomic publication replaced an empty existing directory")
    assert source.is_dir() and occupied.is_dir()
    package = p / "local-package"
    platform = p / "platform"
    package.mkdir()
    (platform / "ports/common").mkdir(parents=True)
    script = platform / "ports/common/rgds-panels.sh"
    script.write_text("#!/bin/sh\n# synthetic panel helper\n")
    subprocess.run(["git", "init", "-q", str(platform)], check=True)
    subprocess.run(["git", "-C", str(platform), "add", "."], check=True)
    subprocess.run(["git", "-C", str(platform), "-c", "user.name=fixture",
                    "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture"], check=True)
    pin = subprocess.check_output(["git", "-C", str(platform), "rev-parse", "HEAD"], text=True).strip()
    (package / "renderer-commit.txt").write_text(pin + "\n")
    menu = "rg64_oot_local_menu"
    fi = {"rg64_oot_local_task_fi", "rg64_oot_local_menu_fps"}
    touch = "rg64_oot_local_touch_action"
    symbols = "; ".join(sorted(EXPORTS - {menu, touch} - fi))
    fi_symbols = "; ".join(sorted(fi))
    versions = p / "versions"
    versions.write_text(f"RGDS64_LOCAL_1 {{ global: {symbols}; local: *; }};\n"
                        f"RGDS64_LOCAL_2 {{ global: {menu}; }} RGDS64_LOCAL_1;\n"
                        f"RGDS64_LOCAL_3 {{ global: {fi_symbols}; }} RGDS64_LOCAL_2;\n"
                        f"RGDS64_LOCAL_4 {{ global: {touch}; }} RGDS64_LOCAL_3;\n")
    functions = "\n".join(f"int {n}(void) {{ return puts(\"fixture\"); }}" for n in sorted(EXPORTS))
    library = package / SONAME
    subprocess.run([*cc, "-shared", "-fPIC", f"-Wl,-soname,{SONAME}",
                    f"-Wl,--version-script,{versions}", "-x", "c", "-o", str(library), "-"],
                   input="#include <stdio.h>\n" + functions, text=True, check=True)
    (package / "SHA256SUMS").write_text(f"{digest(library)} {SONAME}\n")
    entry = p / "entry.c"
    entry.write_text("extern int rg64_oot_local_menu(void);\n"
                     f"const unsigned int port_native_cart_id = {identity}u;\n"
                     "int main(void) { return rg64_oot_local_menu(); }\n")
    subprocess.run([*cc, "-no-pie", "-Wl,--build-id=sha1", "-o", str(elf), str(entry), str(library)], check=True)
    sdk = os.getenv("BANANA_SDK")
    if sdk:
        runtime = loader_probe(elf, Path(sdk), library, p / "loader.log")
        assert runtime[SONAME] == library.resolve()
        assert "libc.so.6" in runtime
        print("Firmware loader: synthetic AArch64 ELF resolved only pinned DSO and BananaOS libraries")
    local_id = re.findall(r"Build ID: ([0-9a-f]{40})\b",
                          subprocess.check_output(["readelf", "-n", str(elf)], text=True))[0]
    json_file(link_report, dict(receipt, profile="banana-local", renderer=pin, native_platform=pin,
                                local_library_sha256=digest(library), local_loader_verified=True,
                                elf_sha256=digest(elf), build_id=local_id,
                                launcher_sha256=digest(ROOT / "tools/oot-arm64-local-launch.sh")))
    local = p / "ZeldaOoT-ZC-ARM64-local"
    args = (linked, assets, local, "--audio", audio, "--local-package", package, "--platform-source", platform)
    original = script.read_bytes()
    script.write_text("modified\n")
    run(*args, expected="companion-panel helper is not from the pinned platform")
    assert not local.exists()
    script.write_bytes(original)
    run(*args)
    run("--verify-package", local)
    assert (local / SONAME).is_file() and not (local / "rgds64-oot-zc").exists()
    assert digest(local / "launch-zc.sh") == digest(ROOT / "tools/oot-arm64-local-launch.sh")
    print("ARM64 stage: worker-free BananaOS ELF/renderer verified; modified pinned platform helper refused")

    from oot_diagnostic import diagnostic_policy
    # Same ELF and cart, but an incomplete semantic review is only
    # stageable through explicit diagnostic mode and a separate name.
    dp=dict(pack,coverage_complete=False,
            unresolved={"scene":"layout changed (1 exported offsets); review whole/partial DMA and hardcoded offsets"},
            packed={"scene":{}},retained={},layout_deltas={"scene":{}})
    json_file(asset_report,dp)
    diag=diagnostic_policy(dp)
    lr=json.loads(link_report.read_text())
    lr.update(first_boot_eligible=False,diagnostic_eligible=True,diagnostic=diag,
              asset_report_sha256=digest(asset_report))
    json_file(link_report,lr)
    dd=p/"ZeldaOoT-ZC-ARM64-diagnostic-test"
    da=(linked,assets,dd,"--audio",audio,"--local-package",package,"--platform-source",platform)
    run(*da,expected="diagnostic stage requires")
    run(*da,"--diagnostic")
    run("--verify-package",dd)
    saved=json.loads((dd/"native-provenance.json").read_text())
    assert saved["diagnostic"]["unresolved_count"]==1 and saved["assets_certified"] is False
    assert (dd/"native-asset-report.json").read_bytes()==asset_report.read_bytes()
    (dd/"native-asset-report.json").write_text("{}")
    run("--verify-package",dd,expected="staged file checksum mismatch: native-asset-report.json")
    print("Diagnostic stage: semantic reviews preserved, explicit isolation and embedded identity verified")
