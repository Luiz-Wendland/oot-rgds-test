#!/usr/bin/env python3
"""Lower marked static Gfx address words without widening Gfx.

Only simple file-scope Gfx arrays with braced commands or paired bare words
are supported. Unknown shapes fail, rather than silently truncating pointers
or guessing array indices. A final ELF pass resolves native 64-bit address
records into checked guest words. No private data is uploaded.
"""
import argparse
import re
import struct
from pathlib import Path
from elfmini import Elf, SHF_ALLOC, SHF_EXEC, SHT_PROGBITS

MARK = "__oot_static_guest"
SECTION = ".oot_gfx_fixups"
TOKEN = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[A-Za-z_]\w*|[0-9][A-Za-z_0-9.]*|[^\s]')
OPEN = {"(": ")", "[": "]", "{": "}"}


def lower(text):
    tokens = list(TOKEN.finditer(text))
    words = [t[0] for t in tokens]
    pairs, stack, depth = {}, [], []
    braces = 0
    for i, w in enumerate(words):
        depth.append(braces)
        if w in OPEN:
            stack.append((w, i))
            if w == "{":
                braces += 1
        elif w in OPEN.values():
            if not stack or OPEN[stack[-1][0]] != w:
                raise ValueError("unbalanced preprocessed C")
            op, start = stack.pop()
            pairs[start] = i
            if op == "{":
                braces -= 1
    if stack:
        raise ValueError("unclosed preprocessed C delimiters")
    markers = {i for i, w in enumerate(words) if w == MARK}
    if not markers:
        return text, 0
    edits, records, done = [], [], set()

    def split(a, b):
        parts = []
        start = a
        i = a
        while i < b:
            if words[i] in OPEN:
                i = pairs[i] + 1
                continue
            if words[i] == ",":
                parts.append((start, i))
                start = i + 1
            i += 1
        if start < b:
            parts.append((start, b))
        return parts

    for i, word in enumerate(words):
        if word != "Gfx" or depth[i] or i + 2 >= len(words):
            continue
        j = i + 1
        while words[j] in ("const", "volatile"):
            j += 1
        name = words[j]
        if not re.fullmatch(r"[A-Za-z_]\w*", name) or words[j+1] != "[":
            continue
        j = pairs[j+1] + 1
        while j + 1 < len(words) and words[j] == "__attribute__" and words[j+1] == "(":
            j = pairs[j+1] + 1
        if words[j:j+2] != ["=", "{"]:
            continue
        a, b = j + 1, pairs[j+1]
        if not any(a < k < b for k in markers):
            continue
        index, flat_words = 0, 0
        for x, y in split(a+1, b):
            hits = [k for k in markers if x < k < y]
            if words[x] != "{" or pairs.get(x) != y-1:
                # Texture rectangles emit their first command as two bare
                # words. C brace elision puts those words in one Gfx.
                if hits or words[x] != "(" or pairs.get(x) != y-1:
                    raise ValueError(f"{name}: unsupported initializer/designator")
                flat_words += 1
                if flat_words == 2:
                    index += 1
                    flat_words = 0
                continue
            if flat_words:
                raise ValueError(f"{name}: incomplete brace-elided Gfx command")
            fields = split(x+1, y-1)
            if not hits:
                index += 1
                continue
            if len(hits) != 1 or len(fields) != 2:
                raise ValueError(f"{name}[{index}]: expected one address in word 1")
            m = hits[0]
            if fields[1][0] != m or words[m+1] != "(" or pairs[m+1] != fields[1][1]-1:
                raise ValueError(f"{name}[{index}]: unsupported address expression")
            end = pairs[m+1]
            expr = text[tokens[m+1].end():tokens[end].start()]
            edits.append((tokens[m].start(), tokens[end].end(), "0u"))
            records.append(
                "static const struct { unsigned long site, value; } "
                f"__oot_fixup_{len(records)} __attribute__((used,section(\"{SECTION}\"),aligned(8))) = "
                f"{{ (unsigned long)&{name}[{index}].words.w1, (unsigned long)({expr}) }};\n"
            )
            done.add(m)
            index += 1
        if flat_words:
            raise ValueError(f"{name}: incomplete brace-elided Gfx command")
    if done != markers:
        raise ValueError(f"{len(markers-done)} static address marker(s) outside supported file-scope Gfx arrays")
    for a, b, repl in sorted(edits, reverse=True):
        text = text[:a] + repl + text[b:]
    return text + "\n/* Native relocation records; never part of a N64 command. */\n" + "".join(records), len(records)


def patch_elf(src, dst, allow_local=False):
    e = Elf(src)
    if e.bits != 64 or e.e != "<" or struct.unpack_from("<HH", e.data, 16) != (2, 183):
        raise ValueError("expected linked little-endian non-PIE AArch64 ET_EXEC")
    dyn=[]
    if allow_local:
        from native_local import require_local_executable, dynamic_relocations
        require_local_executable(src)
        dyn=list(dynamic_relocations(e))
    phoff = struct.unpack_from("<Q", e.data, 32)[0]
    phentsize, phnum = struct.unpack_from("<HH", e.data, 54)
    if phentsize < 56 or not phnum or phoff + phentsize*phnum > len(e.data):
        raise ValueError("invalid program headers")
    loads = []
    for i in range(phnum):
        kind, flags, off, va, _, filesz, memsz, _ = struct.unpack_from("<IIQQQQQQ", e.data, phoff+i*phentsize)
        if kind == 3 and not allow_local:
            raise ValueError("native link probe requires a static executable")
        if kind == 1:
            if va < 0x80400000 or va+memsz > 0x81000000 or filesz > memsz or (filesz and off+filesz > len(e.data)):
                raise ValueError(f"PT_LOAD outside bounded guest static range: {va:#x}+{memsz:#x}")
            loads.append((va, va+filesz, off, flags))
    if not loads:
        raise ValueError("missing PT_LOAD")
    fix = [s for s in e.sections if s.name == SECTION]
    if len(fix) != 1 or fix[0].type != SHT_PROGBITS or fix[0].size % 16:
        raise ValueError("missing/invalid native Gfx relocation section")
    # The loader must not rewrite the checked records or patched Gfx
    # words. Conservatively reserve eight bytes at every relocation.
    def overlaps(start,size):
        return any(addr<start+size and start<addr+8 for addr in dyn)
    if overlaps(fix[0].addr,fix[0].size):
        raise ValueError("dynamic relocation in static Gfx record inventory")
    raw = bytearray(e.data)
    sites = set()
    for site, value in struct.iter_unpack("<QQ", e.section_bytes(fix[0])):
        if overlaps(site,4):
            raise ValueError("dynamic relocation overlaps a checked Gfx word")
        if site in sites or site % 8 != 4 or value > 0xffffffff:
            raise ValueError(f"duplicate/unaligned/unrepresentable Gfx relocation: {site:#x} -> {value:#x}")
        secs = [s for s in e.sections if s.type == SHT_PROGBITS and s.flags & SHF_ALLOC and
                not s.flags & SHF_EXEC and s.name != SECTION and s.addr <= site and site+4 <= s.addr+s.size]
        if len(secs) != 1:
            raise ValueError(f"Gfx relocation site outside one nonexecutable data section: {site:#x}")
        s = secs[0]
        off = s.off + site - s.addr
        if not any(lo <= site and site+4 <= hi and off == fileoff+site-lo
                   for lo, hi, fileoff, flags in loads):
            # GNU ld may combine read-only data and code in one LOAD.
            # The nonexecutable section check above still protects code.
            raise ValueError("Gfx fixup target not in file-backed LOAD")
        if raw[off:off+4] != b"\0"*4:
            raise ValueError("Gfx fixup placeholder is not zero")
        struct.pack_into("<I", raw, off, value)
        sites.add(site)
    with dst.open("xb") as f:
        f.write(raw)
    dst.chmod(0o600)  # Link probe only, not a launchable or distributable game.
    return len(sites)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    a = sub.add_parser("lower")
    a.add_argument("source", type=Path)
    a.add_argument("output", type=Path)
    a = sub.add_parser("elf")
    a.add_argument("source", type=Path)
    a.add_argument("output", type=Path)
    a = p.parse_args()
    if a.mode == "lower":
        text, count = lower(a.source.read_text())
        with a.output.open("x") as f:
            f.write(text)
    else:
        count = patch_elf(a.source, a.output)
    print(f"checked native Gfx address records: {count}")


if __name__ == "__main__":
    main()
