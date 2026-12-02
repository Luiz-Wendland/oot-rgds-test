#!/usr/bin/env python3
"""Local-only preflight; no game or renderer build, no upload, no device access."""
import argparse
import os
from pathlib import Path
import re
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

from elfmini import Elf

DONOR = "62a67e2fecc66386f054973d9557dc327da90e30"
RENDERER = "0a4507b9c20202bc793f7d1012250ddd3aeb3d4c"
errors = []


def check(label, ok, detail=""):
    print(("OK " if ok else "FAIL ") + label + (": " + detail if detail else ""))
    if not ok:
        errors.append(label)
    return ok


def command(args):
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace", check=False)


def git_pin(label, path, pin, clean=False):
    try:
        r = command(["git", "-C", str(path), "rev-parse", "HEAD"])
        top = command(["git", "-C", str(path), "rev-parse", "--show-toplevel"])
        valid = r.returncode == 0 and r.stdout.strip() == pin and top.returncode == 0
        valid = valid and Path(top.stdout.strip()).resolve() == path.resolve()
        if clean and valid:
            valid = command(["git", "-C", str(path), "diff", "--quiet", "HEAD", "--"]).returncode == 0
        return check(label, valid, "expected " + pin[:12] + "; exact checkout required")
    except OSError as e:
        return check(label, False, str(e))


def elf_header(path, cls, order, machine, etype=None):
    try:
        with path.open("rb") as f:
            h = f.read(64)
        endian = "<" if order == 1 else ">"
        return (len(h) >= (52 if cls == 1 else 64)
                and h[:6] == b"\x7fELF" + bytes((cls, order))
                and struct.unpack_from(endian + "H", h, 18)[0] == machine
                and (etype is None or struct.unpack_from(endian + "H", h, 16)[0] == etype))
    except (OSError, struct.error):
        return False


def reference(oot):
    build = oot / "build/ntsc-1.1"
    objects = sorted((build / "src").rglob("*.o"))
    candidates = [p for p in objects
                  if (oot / p.relative_to(build).with_suffix(".c")).is_file()]
    bad = [p for p in candidates if not elf_header(p, 1, 2, 8, 1)]
    check("reference source objects", bool(candidates) and not bad,
          "%d C-source objects; %d invalid ELF32 big-endian MIPS objects" % (len(candidates), len(bad)))
    for p in bad[:8]:
        print("  invalid:", p.relative_to(build))
    for rel in ("src/code/graph.o", "src/code/z_play.o", "src/boot/boot_main.o"):
        check("reference " + rel, elf_header(build / rel, 1, 2, 8, 1))
    rom_elf = build / "oot-ntsc-1.1.elf"
    try:
        assert elf_header(rom_elf, 1, 2, 8, 2)
        symbols = Elf(str(rom_elf)).symbols()
        check("reference linked ELF and symbol table", bool(symbols), "%d symbols" % len(symbols))
    except (OSError, ValueError, AssertionError, IndexError, struct.error):
        check("reference linked ELF and symbol table", False, "build/ntsc-1.1/oot-ntsc-1.1.elf")
    audio_dir = build / "assets/audio"
    audio = sorted(audio_dir.rglob("*.o"))
    audio_bad = [p for p in audio if not elf_header(p, 1, 2, 8, 1)]
    check("reference audio objects", bool(audio) and not audio_bad,
          "%d objects; %d invalid" % (len(audio), len(audio_bad)))
    seq = audio_dir / "sequence_font_table.o"
    try:
        assert elf_header(seq, 1, 2, 8, 1)
        e = Elf(str(seq))
        ro = next(s for s in e.sections if s.name == ".rodata")
        data = e.section_bytes(ro)
        idx = struct.unpack_from(">H", data)[0]
        check("sequence_font_table.o", 2 <= idx <= len(data) and idx % 2 == 0)
    except (OSError, ValueError, AssertionError, IndexError, struct.error, StopIteration):
        check("sequence_font_table.o", False, "missing/invalid audio reference")
    check("extracted NTSC 1.1 assets", (oot / "extracted/ntsc-1.1").is_dir())


def cart_map(swapmap, cart):
    if not swapmap:
        if cart:
            check("cart/swapmap pair", False, "set RGDS_ZC_SWAPMAP with RGDS_ZC_CART")
        return
    try:
        raw = Path(swapmap).read_bytes()
        if len(raw) < 17 or raw[:8] != b"OOTSWP1\0":
            raise ValueError("bad swapmap signature")
        size, crc = struct.unpack_from("<II", raw, 8)
        if not 4 <= size <= 64 << 20:
            raise ValueError("bad swapmap length")
        dec = zlib.decompressobj(-15)
        unpacked = dec.decompress(raw[16:], size + 1)
        if len(unpacked) != size or not dec.eof or (zlib.crc32(unpacked) & 0xffffffff) != crc:
            raise ValueError("swapmap decompression/CRC mismatch")
        check("swapmap integrity", True)
        if cart:
            p = Path(cart)
            with p.open("rb") as f:
                f.seek(-32, os.SEEK_END)
                t = f.read(32)
            ver, n, ident = struct.unpack_from("<III", t, 16)
            check("existing cart matches swapmap",
                  t.startswith(b"OOTMIYOO-CART") and ver == 2 and
                  n == p.stat().st_size and ident == crc,
                  "trailer check only; does not validate all ROM-derived bytes")
    except (OSError, ValueError, struct.error, zlib.error) as e:
        check("cart/swapmap integrity", False, str(e))


def static_probe(cc, deps):
    # Link only; never run this binary or compile RGDS64.
    code = """
#define _GNU_SOURCE
#include <sys/mman.h>
#include <xf86drm.h>
#include <xf86drmMode.h>
#include <alsa/asoundlib.h>
int main(void) {
    snd_pcm_t *pcm = 0;
    int fd = memfd_create("preflight", MFD_CLOEXEC);
    drmModeRes *res = drmModeGetResources(fd);
    if (res) drmModeFreeResources(res);
    return snd_pcm_open(&pcm, "default", SND_PCM_STREAM_PLAYBACK, 0);
}
"""
    try:
        with tempfile.TemporaryDirectory(prefix="oot-zc-link-probe-") as td:
            p = Path(td)
            src, binary = p / "probe.c", p / "probe"
            src.write_text(code)
            r = command(cc + ["-std=gnu99", "-O2", "-static", "-no-pie", "-marm",
                              "-mcpu=cortex-a7", "-mfpu=neon-vfpv4", "-mfloat-abi=hard",
                              "-I" + str(deps / "include"), "-I" + str(deps / "include/libdrm"),
                              str(src), "-L" + str(deps / "lib"),
                              "-ldrm", "-lasound", "-ldl", "-lrt", "-lm", "-lpthread",
                              "-o", str(binary)])
            if not check("ARMHF static DRM/ALSA/memfd link probe", r.returncode == 0):
                print(r.stdout[-8000:])
                return
            header = binary.read_bytes()[:52]
            hardfloat = bool(struct.unpack_from("<I", header, 36)[0] & 0x400)
            r = command(["readelf", "-lW", str(binary)])
            check("probe ELF32 ARM hard-float without interpreter",
                  elf_header(binary, 1, 1, 40, 2) and hardfloat and
                  r.returncode == 0 and not re.search(r"\bINTERP\b", r.stdout))
    except (OSError, ValueError, struct.error) as e:
        check("ARMHF static link probe", False, str(e))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-link-probe", action="store_true", help="inspect inputs without invoking a compiler")
    args = parser.parse_args()
    env = os.environ
    names = ("ROOT", "OOT", "OUT", "TC", "RGDS_DEPS", "RGDS64_SOURCE")
    values = {n: env.get(n, "") for n in names}
    env_ok = [check("environment " + n,
                    bool(v) and Path(v).is_absolute() and not any(c.isspace() for c in v))
              for n, v in values.items()]
    if not all(env_ok):
        # Report every missing field as well; do not resolve paths relative
        # to the wrong directory in the legacy build driver.
        for n, v in values.items():
            if not v or not Path(v).is_absolute() or any(c.isspace() for c in v):
                print("  set an absolute whitespace-free path for", n)
        return 2
    root, oot, out, tc, deps, renderer = (Path(values[n]) for n in names)
    check("workspace root", root.is_dir())
    git_pin("NTSC 1.1 decomp revision", oot, DONOR)
    git_pin("pinned RGDS64 checkout", renderer, RENDERER, clean=True)
    for rel in ("include/rg64_oot_zc_client.h", "include/rg64_oot_zc_wire.h", "adapters/oot/zc_client.c"):
        check("renderer input " + rel, (renderer / rel).is_file())
    for exe in ("git", "readelf", "python3"):
        check("host tool " + exe, bool(shutil.which(exe)))
    cc = shlex.split(env.get("CC") or str(tc) + "-gcc")
    nm = env.get("NM") or str(tc) + "-nm"
    objcopy = env.get("OBJCOPY") or str(tc) + "-objcopy"
    tools_ok = True
    for name, exe in (("compiler", cc[0] if cc else ""), ("nm", nm), ("objcopy", objcopy)):
        tools_ok = check("ARMHF " + name, bool(exe and shutil.which(exe))) and tools_ok
    if tools_ok:
        try:
            r = command(cc + ["-dumpmachine"])
            tools_ok = check("compiler target", r.returncode == 0 and
                             "arm" in r.stdout and "gnueabihf" in r.stdout, r.stdout.strip())
        except OSError as e:
            tools_ok = check("compiler target", False, str(e))
    deps_ok = True
    for rel in ("include/xf86drm.h", "include/xf86drmMode.h", "include/libdrm/drm.h",
                "include/alsa/asoundlib.h", "lib/libdrm.a", "lib/libasound.a"):
        p = deps / rel
        ok = p.is_file() and p.stat().st_size > 0
        deps_ok = check("ARMHF prefix " + rel, ok) and deps_ok
    reference(oot)
    symdir = Path(env.get("SYMDIR") or str(root / "oot-arm"))
    print("INFO optional legacy symbol map:", "present" if (symdir / "oot-syms.ld").is_file() else "absent; generated symbols still required")
    swapmap, cart = env.get("RGDS_ZC_SWAPMAP"), env.get("RGDS_ZC_CART")
    cart_map(swapmap, cart)
    if not swapmap:
        check("swapmap regeneration input", (oot / "baseroms/ntsc-1.1/baserom-decompressed.z64").is_file(),
              "or set RGDS_ZC_SWAPMAP to the verified existing map")
    for name in ("RGDS_ZC_WORKER", "RGDS_ZC_AUDIO"):
        if env.get(name):
            p = Path(env[name])
            check(name + " AArch64 executable", elf_header(p, 2, 1, 183) and os.access(p, os.X_OK))
    if tools_ok and deps_ok and not args.no_link_probe:
        static_probe(cc, deps)
    elif args.no_link_probe:
        print("INFO link probe skipped explicitly; static link is not yet validated")
    print("Preflight:", "%d failed checks" % len(errors) if errors else
          ("inspection passed; link probe skipped" if args.no_link_probe else "all checks passed"))
    return 2 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
