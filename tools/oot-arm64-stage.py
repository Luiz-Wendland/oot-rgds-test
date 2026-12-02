#!/usr/bin/env python3
"""Stage a reviewed private ARM64 first-boot candidate, never an existing install."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import zlib
from elfmini import Elf
from oot_diagnostic import diagnostic_policy, linked_cart_id
from native_local import SONAME, package_library, require_local_executable

MARKER = b"RGDS64-ZC-EXPERIMENT-1\n"
TRAILER = struct.Struct("<16sIIII")
PROFILE_FILES = {
    "banana-local": {SONAME, "rgds-panels.sh"},
    "banana-zc": {"rgds64-oot-zc"},
}
BASE_FILES = {"oot-zc", "oot64.cart", "rgds-audio-bridge", ".rgds64-zc-session", "launch-zc.sh"}


def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"expected a regular file: {path}")
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def executable(p, *, game=False):
    e = Elf(p)
    kinds = (2,) if game else (2, 3)
    if (e.bits != 64 or e.e != "<" or int.from_bytes(e.data[18:20], "little") != 183
            or int.from_bytes(e.data[16:18], "little") not in kinds):
        raise ValueError(f"not an AArch64 executable: {p.name}")


def elf_build_id(path):
    notes = subprocess.check_output(["readelf", "-n", str(path)], text=True, env={**os.environ, "LC_ALL": "C"})
    ids = re.findall(r"Build ID: ([0-9a-f]{40})\b", notes)
    if len(ids) != 1:
        raise ValueError("missing or ambiguous GNU build ID on private ELF")
    return ids[0]


def verify_cart(path, identity):
    if type(identity) is not int or not 0 < identity <= 0xffffffff:
        raise ValueError("invalid native cart identity")
    with path.open("rb") as file:
        size = os.fstat(file.fileno()).st_size
        if not 96 <= size <= 0x0fc00000:
            raise ValueError("invalid native cart size")
        file.seek(-TRAILER.size, os.SEEK_END)
        trailer = TRAILER.unpack(file.read(TRAILER.size))
        if trailer != (b"OOT64-CART-v1".ljust(16, b"\0"), 1, size, identity, 0):
            raise ValueError("native cart trailer/identity mismatch")
        file.seek(0)
        left = size - TRAILER.size
        crc = 0
        while left:
            chunk = file.read(min(left, 1024 * 1024))
            if not chunk:
                raise ValueError("native cart truncated while reading")
            crc = zlib.crc32(chunk, crc)
            left -= len(chunk)
        if crc != identity:
            raise ValueError("native cart payload CRC mismatch")


def verify_package(dest, receipt):
    profile = receipt["profile"]
    expected = receipt["sha256"]
    diagnostic = receipt.get("diagnostic")
    extra = {"native-asset-report.json"} if diagnostic is not None else set()
    if set(expected) != BASE_FILES | PROFILE_FILES[profile] | extra:
        raise ValueError("incomplete or unexpected package integrity inventory")
    for name, hashed in expected.items():
        if digest(dest / name) != hashed:
            raise ValueError(f"staged file checksum mismatch: {name}")
    if (dest / ".rgds64-zc-session").read_bytes() != MARKER:
        raise ValueError("wrong isolated native-session marker")
    saves = dest / "saves-zc"
    if saves.is_symlink() or not saves.is_dir():
        raise ValueError("missing isolated saves directory")
    elf = dest / "oot-zc"
    executable(elf, game=True)
    if elf_build_id(elf) != receipt["build_id"]:
        raise ValueError("staged executable build ID mismatch")
    verify_cart(dest / "oot64.cart", receipt["cart_id"])
    if diagnostic is not None:
        if profile!="banana-local" or not dest.name.startswith("ZeldaOoT-ZC-ARM64-diagnostic-"):
            # Temporary staging directory is named package; final name is
            # checked by stage() before publication and by --verify-package.
            if profile!="banana-local" or dest.name!="package":
                raise ValueError("diagnostic package must remain isolated")
        pack = json.loads((dest/"native-asset-report.json").read_text())
        if (diagnostic_policy(pack,diagnostic["wire_deferred"])!=diagnostic or
                pack["cart_id"]!=receipt["cart_id"] or
                pack["cart_sha256"]!=expected["oot64.cart"] or
                pack["port"]!=receipt["port"] or linked_cart_id(elf)!=receipt["cart_id"]):
            raise ValueError("diagnostic asset coverage or embedded cart identity mismatch")


def publish(source, dest):
    # POSIX os.rename can replace an empty directory created between the check
    # and publication. Linux renameat2 gives an atomic no-replace guarantee.
    libc = ctypes.CDLL(None, use_errno=True)
    rename = getattr(libc, "renameat2", None)
    if rename is None:
        raise OSError("atomic no-replace staging needs Linux renameat2")
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(dest), 1):
        value = ctypes.get_errno()
        raise OSError(value, f"could not publish isolated stage: {os.strerror(value)}", dest)


def stage(a):
    linked, assets, audio = (x.resolve() for x in (a.linked, a.assets, a.audio))
    dest = a.dest.parent.resolve(strict=True) / a.dest.name
    worker = a.worker.resolve() if a.worker else None
    package = a.local_package.resolve() if a.local_package else None
    platform = a.platform_source.resolve() if a.platform_source else None
    if not re.fullmatch(r"ZeldaOoT-ZC-ARM64-.+", dest.name):
        raise ValueError("choose a new ZeldaOoT-ZC-ARM64-* directory")
    if a.diagnostic != dest.name.startswith("ZeldaOoT-ZC-ARM64-diagnostic-"):
        raise ValueError("diagnostic stage requires --diagnostic and ZeldaOoT-ZC-ARM64-diagnostic-* destination")
    if os.path.lexists(dest):
        raise ValueError("stage destination already exists; no existing install was changed")
    if any(dest == x or dest.is_relative_to(x) or x.is_relative_to(dest)
           for x in (linked, assets, audio, *[p for p in (worker, package, platform) if p])):
        raise ValueError("stage must not overlap source inputs")
    r = json.loads((linked / "link-report.json").read_text())
    pack = json.loads((assets / "asset-report.json").read_text())
    elf = linked / "native-link-probe.elf"
    cart = assets / "oot64.cart"
    diagnostic = None
    if a.diagnostic:
        if r.get("diagnostic_eligible") is not True or r.get("first_boot_eligible") is not False or r["profile"]!="banana-local":
            raise ValueError("link was not explicitly validated for diagnostic boot")
        diagnostic = diagnostic_policy(pack, r["diagnostic"]["wire_deferred"])
        if diagnostic != r["diagnostic"]:
            raise ValueError("diagnostic coverage changed since linking")
    elif (r.get("first_boot_eligible") is not True or r.get("diagnostic_eligible")
          or pack["coverage_complete"] is not True or pack["unresolved"]):
        raise ValueError("incomplete/mismatched private link or assets")
    if (r.get("link_layout_verified") is not True
            or r["native_cart_id"] != pack["cart_id"] or r["port"] != pack["port"]
            or r["decomp"] != pack["decomp"]
            or r["asset_report_sha256"] != digest(assets / "asset-report.json")
            or r["cart_sha256"] != digest(cart) or r["cart_sha256"] != pack["cart_sha256"]
            or r["elf_sha256"] != digest(elf)):
        raise ValueError("incomplete/mismatched private link or assets")
    executable(elf, game=True)
    if elf_build_id(elf) != r.get("build_id"):
        raise ValueError("private link report does not match executable build ID")
    verify_cart(cart, r["native_cart_id"])
    audio_hash = digest(audio)
    executable(audio)
    files = [(elf, "oot-zc", 0o700, r["elf_sha256"]),
             (cart, "oot64.cart", 0o600, r["cart_sha256"]),
             (audio, "rgds-audio-bridge", 0o700, audio_hash)]
    if diagnostic is not None:
        if linked_cart_id(elf)!=pack["cart_id"]:
            raise ValueError("diagnostic executable cart identity mismatch")
        files.append((assets/"asset-report.json", "native-asset-report.json", 0o600, r["asset_report_sha256"]))
    here = Path(__file__).resolve().parent
    local = r["profile"] == "banana-local"
    template = here / ("oot-arm64-local-launch.sh" if local else "oot-zc-stage.sh")
    script = template.read_bytes()
    if hash_bytes(script) != r.get("launcher_sha256"):
        raise ValueError("launcher source differs from the one recorded by the linker")
    if local:
        if worker or not package or not platform or r.get("local_loader_verified") is not True:
            raise ValueError("local stage needs matching package and platform, no graphics worker")
        library = package_library(package, r["renderer"])
        if digest(library) != r["local_library_sha256"]:
            raise ValueError("local library differs from the one used by the linker")
        require_local_executable(elf)

        def git(*args):
            return subprocess.check_output(["git", "-C", str(platform), *args])

        panels_rel = "ports/common/rgds-panels.sh"
        panels = platform / panels_rel
        if git("rev-parse", "HEAD").decode().strip() != r["native_platform"]:
            raise ValueError("wrong common platform revision")
        panel_hash = hash_bytes(git("show", f'{r["native_platform"]}:{panels_rel}'))
        if digest(panels) != panel_hash:
            raise ValueError("local companion-panel helper is not from the pinned platform")
        files += [(library, SONAME, 0o600, r["local_library_sha256"]),
                  (panels, "rgds-panels.sh", 0o600, panel_hash)]
    else:
        if not worker or package or platform or r["profile"] != "banana-zc":
            raise ValueError("worker stage requires the matching v4 graphics worker")
        executable(worker)
        wdir = worker.parent
        if (wdir / "renderer-commit.txt").read_text().strip() != r["renderer"]:
            raise ValueError("wrong renderer revision")
        expected = [line.split()[0] for line in (wdir / "SHA256SUMS").read_text().splitlines()
                    if len(line.split()) == 2 and line.split()[1] == "rgds64-oot-zc"]
        if expected != [digest(worker)]:
            raise ValueError("worker checksum mismatch")
        files.append((worker, "rgds64-oot-zc", 0o700, expected[0]))
        script = script.split(b"<<'LAUNCH'\n", 1)[1].split(b"\nLAUNCH\n", 1)[0]
        old = b'exec ./oot-zc "$@"'
        if script.count(old) != 1:
            raise ValueError("launcher anchor changed")
        script = script.replace(old, b'export RG64_ZC_DISABLE_FI=1 RGDS_ZC_SHARE_STATICS=0\n'
                                b'exec ./oot-zc --native-first-boot "$@"')
    script = script.rstrip(b"\n") + b"\n"
    receipt = {"port": r["port"], "renderer": r["renderer"], "native_platform": r.get("native_platform"),
               "profile": r["profile"], "cart_id": r["native_cart_id"], "build_id": r["build_id"],
               "launcher_source_sha256": r["launcher_sha256"], "booted": False,
               "sha256": {name: expected for _, name, _, expected in files}}
    if diagnostic is not None:
        receipt["diagnostic"] = diagnostic
        receipt["assets_certified"] = False
    receipt["sha256"].update({"launch-zc.sh": hash_bytes(script), ".rgds64-zc-session": hash_bytes(MARKER)})
    with tempfile.TemporaryDirectory(prefix=".oot-stage-", dir=dest.parent) as scratch:
        candidate = Path(scratch) / "package"
        candidate.mkdir(mode=0o700)
        for source, name, mode, _ in files:
            shutil.copyfile(source, candidate / name)
            (candidate / name).chmod(mode)
        (candidate / "saves-zc").mkdir(mode=0o700)
        (candidate / ".rgds64-zc-session").write_bytes(MARKER)
        (candidate / "launch-zc.sh").write_bytes(script)
        (candidate / "launch-zc.sh").chmod(0o700)
        verify_package(candidate, receipt)
        (candidate / "native-provenance.json").write_text(json.dumps(receipt, indent=2) + "\n")
        publish(candidate, dest)
    print("Private AArch64 diagnostic test staged; unresolved reviews retained." if diagnostic is not None else
          "Private AArch64 test staged. First run only from the new isolated directory.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("linked", type=Path, nargs="?")
    p.add_argument("assets", type=Path, nargs="?")
    p.add_argument("worker", type=Path, nargs="?")
    p.add_argument("dest", type=Path, nargs="?")
    p.add_argument("--diagnostic", action="store_true", help="stage an explicitly validated diagnostic link only")
    p.add_argument("--local-package", type=Path)
    p.add_argument("--platform-source", type=Path)
    p.add_argument("--audio", type=Path, help="native audio bridge from the local compatible build")
    p.add_argument("--verify-package", type=Path, metavar="DIRECTORY",
                   help="check recorded hashes in an existing package; never open or modify saves")
    a = p.parse_args()
    os.umask(0o077)
    try:
        if a.verify_package:
            if any((a.linked, a.assets, a.worker, a.dest, a.audio, a.local_package, a.platform_source, a.diagnostic)):
                p.error("--verify-package cannot be combined with staging arguments")
            dest = a.verify_package
            receipt = json.loads((dest / "native-provenance.json").read_text())
            if receipt.get("diagnostic") is not None and not dest.name.startswith("ZeldaOoT-ZC-ARM64-diagnostic-"):
                raise ValueError("diagnostic package must retain its isolated name")
            verify_package(dest, receipt)
            print("Private AArch64 package matches its recorded file hashes and identities." +
                  (" DIAGNOSTIC ONLY; outstanding asset reviews retained." if receipt.get("diagnostic") is not None else ""))
        else:
            if not (a.linked and a.assets and a.audio):
                p.error("staging requires linked, assets, dest and --audio")
            # Three positionals mean a local package; four allow a graphics worker.
            if a.dest is None:
                a.dest, a.worker = a.worker, None
            if a.dest is None:
                p.error("staging requires a new destination")
            stage(a)
    except (OSError, TypeError, ValueError, KeyError, IndexError, struct.error, subprocess.SubprocessError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
