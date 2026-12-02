#!/usr/bin/env python3
"""Apply LP64-only header corrections to a disposable include tree.

Never run against the original decomp checkout. The caller first copies the
headers into its own workspace (or runs the existing oot-patch.py). Exact
anchors intentionally reject an unexpected revision. This fixes the known
scalar/RSP command widths, NOT all pointer-bearing N64 asset structures.
"""
import argparse
import re
from pathlib import Path


def patch_headers(tree):
    changes = {
        "ultra64/ultratypes.h": [
            ("typedef signed long            s32;", "typedef signed int             s32;"),
            ("typedef unsigned long          u32;", "typedef unsigned int           u32;"),
        ],
        "ultra64/gbi.h": [
            ("typedef long int Mtx_t[4][4];", "typedef s32 Mtx_t[4][4];"),
            ("    long int force_structure_alignment;", "    s32 force_structure_alignment;"),
            ("        unsigned long color;", "        u32 color;"),
            # Gnoop is an 8-byte command, not a host callback record.
            # These views alias word 1; widening them widens the Gfx
            # union and corrupts every display-list stride on LP64.
            # Consumers must explicitly resolve guest addresses rather
            # than treating these values as native pointers.
            ("        void       (*callback)();", "        unsigned int callback;"),
            ("        const char*  str;", "        unsigned int str;"),
            ("        void*        addr;", "        unsigned int addr;"),
            *[(f"    unsigned long w{i};", f"    u32 w{i};") for i in range(4)],
            ("# define FTOFIX32(x) (long)((x) * (float)0x00010000)",
             "# define FTOFIX32(x) (s32)((x) * (float)0x00010000)"),
        ],
        "ultra64/gs2dex.h": [
            # The RSP reads a 32-bit guest address in both 40-byte
            # background descriptors. Do not widen it to a host pointer.
            ("u64  *imagePtr;\t/* texture source address on DRAM */\n"
             "  u16\timageLoad;\t/* which to use, LoadBlock or  LoadTile */",
             "u32   imagePtr;\t/* 32-bit guest texture address */\n"
             "  u16\timageLoad;\t/* which to use, LoadBlock or  LoadTile */"),
            ("u64  *imagePtr;\t/* texture source address on DRAM */\n"
             "  u16\timageLoad;\t/* Which to use, LoadBlock or LoadTile? */",
             "u32   imagePtr;\t/* 32-bit guest texture address */\n"
             "  u16\timageLoad;\t/* Which to use, LoadBlock or LoadTile? */"),
        ],
        "libc/stddef.h": [
            ("""#if !defined(_MIPS_SZLONG) || (_MIPS_SZLONG == 32)
typedef unsigned int    size_t;
#endif
#if defined(_MIPS_SZLONG) && (_MIPS_SZLONG == 64)
typedef unsigned long   size_t;
#endif""", "typedef __SIZE_TYPE__ size_t;"),
        ],
        "libc/stdint.h": [
            # The donor's freestanding stdint only supplies pointer typedefs
            # and limits. Native port headers also need fixed-width names
            # when compiled against this private tree with -nostdinc.
            ("""typedef signed long intptr_t;
typedef unsigned long uintptr_t;""",
             """typedef __INT8_TYPE__ int8_t;
typedef __UINT8_TYPE__ uint8_t;
typedef __INT16_TYPE__ int16_t;
typedef __UINT16_TYPE__ uint16_t;
typedef __INT32_TYPE__ int32_t;
typedef __UINT32_TYPE__ uint32_t;
typedef __INT64_TYPE__ int64_t;
typedef __UINT64_TYPE__ uint64_t;
typedef __INTPTR_TYPE__ intptr_t;
typedef __UINTPTR_TYPE__ uintptr_t;"""),
            ("#define INTPTR_MIN  INT32_MIN", "#define INTPTR_MIN  (-__INTPTR_MAX__ - 1)"),
            ("#define INTPTR_MAX  INT32_MAX", "#define INTPTR_MAX  __INTPTR_MAX__"),
            ("#define UINTPTR_MAX UINT32_MAX", "#define UINTPTR_MAX __UINTPTR_MAX__"),
        ],
    }
    pending = {}
    for name, replacements in changes.items():
        path = tree / name
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"expected private regular header: {path}")
        text = path.read_text()
        for before, after in replacements:
            if text.count(before) != 1:
                raise ValueError(f"unexpected header {name}: {before!r}")
            text = text.replace(before, after)
        pending[path] = text
    # Explicit pointer-bearing GBI macros only. Numeric command words,
    # e.g. combiner and render-mode flags, are not guest addresses.
    gbi = tree / "ultra64/gbi.h"
    text = pending[gbi]
    static = {
        "gsDma1p": ("s",), "gsDma2p": ("adrs",), "gsSPVertex": ("v",),
        "gsSPBranchLessZrg": ("dl",), "gsSPBranchLessZraw": ("dl",),
        "gsSPLoadUcodeEx": ("uc_dstart", "uc_start"), "gsSPDma_io": ("dram",),
        "gsSetImage": ("i",),
    }
    dynamic = {"g" + name[2:]: args for name, args in static.items()}
    # Function-like macros consist of a first line and backslash continued
    # lines. Require each known pointer cast to occur exactly once.
    # Scan the exact backslash continuations of each macro.
    lines = text.splitlines(keepends=True)
    seen_s, seen_d = set(), set()
    i = 0
    while i < len(lines):
        m = re.match(r"^#[ \t]*define[ \t]+(\w+)\(", lines[i])
        if not m or m[1] not in static and m[1] not in dynamic:
            i += 1
            continue
        j = i + 1
        while lines[j-1].rstrip("\r\n").endswith("\\") and j < len(lines):
            j += 1
        chunk = "".join(lines[i:j])
        name = m[1]
        args = static.get(name, dynamic.get(name))
        for arg in args:
            cast = re.compile(r"\(unsigned int\)\s*\(" + re.escape(arg) + r"\)")
            # gSPVertex has several conditional definitions, only the
            # F3DEX2 direct implementation contains the pointer cast.
            n = len(cast.findall(chunk))
            if not n and name in ("gsSPVertex", "gSPVertex"):
                continue
            if n != 1:
                raise ValueError(f"unexpected GBI pointer cast: {name}/{arg}: {n}")
            macro = "OOT_STATIC_GUEST" if name in static else "OOT_DYNAMIC_GUEST"
            chunk = cast.sub(f"{macro}({arg})", chunk)
            (seen_s if name in static else seen_d).add((name, arg))
        lines[i:j] = [chunk]
        i += 1
    expected_s = {(name, arg) for name, args in static.items() for arg in args}
    expected_d = {(name, arg) for name, args in dynamic.items() for arg in args}
    if seen_s != expected_s or seen_d != expected_d:
        raise ValueError(f"missing GBI guest-address anchors: {expected_s-seen_s}, {expected_d-seen_d}")
    prelude = """
/* Generated LP64 guest-address boundary. Static addresses are lowered by
 * oot-arm64-fixups.py after preprocessing, then resolved by the linker.
 * Runtime native pointers are checked before entering a 32-bit command. */
#ifdef OOT_ARM64_RAW_INITIALIZERS
/* Explicit negative-control compile only; cannot pass the link gate. */
#define OOT_STATIC_GUEST(x) ((unsigned int)(__UINTPTR_TYPE__)(x))
#else
#define OOT_STATIC_GUEST(x) __oot_static_guest(x)
#endif
#define OOT_DYNAMIC_GUEST(x) (__extension__ ({ \\
    __UINTPTR_TYPE__ __oot_address = (__UINTPTR_TYPE__)(x); \\
    if (__oot_address > 0xffffffffu) __builtin_trap(); \\
    (unsigned int)__oot_address; }))
"""
    # Insert before the first macro using it, inside the C section.
    text = "".join(lines)
    anchor = "#define gDma1p(pkt, c, s, l, p)"
    if text.count(anchor) != 1:
        raise ValueError("GBI guest prelude anchor changed")
    pending[gbi] = text.replace(anchor, prelude + "\n" + anchor, 1)
    for path, text in pending.items():
        path.write_text(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("include_tree", type=Path)
    args = parser.parse_args()
    patch_headers(args.include_tree.resolve())
