#!/usr/bin/env python3
"""Apply LP64-only header corrections to a disposable include tree.

Never run against the original decomp checkout. The caller first copies the
headers into its own workspace (or runs the existing oot-patch.py). Exact
anchors intentionally reject an unexpected revision. This fixes the known
scalar/RSP command widths, NOT all pointer-bearing N64 asset structures.
"""
import argparse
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
        "libc/stddef.h": [
            ("""#if !defined(_MIPS_SZLONG) || (_MIPS_SZLONG == 32)
typedef unsigned int    size_t;
#endif
#if defined(_MIPS_SZLONG) && (_MIPS_SZLONG == 64)
typedef unsigned long   size_t;
#endif""", "typedef __SIZE_TYPE__ size_t;"),
        ],
        "libc/stdint.h": [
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
    for path, text in pending.items():
        path.write_text(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("include_tree", type=Path)
    args = parser.parse_args()
    patch_headers(args.include_tree.resolve())
