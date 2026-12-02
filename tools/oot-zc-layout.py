#!/usr/bin/env python3
"""Audit exactly the two linker-isolated ranges before allowing a local boot."""
from pathlib import Path
import struct
import sys

from elfmini import Elf, SHF_ALLOC, SHF_WRITE, SHF_EXEC, SHT_NOBITS, SHT_PROGBITS

path = Path(sys.argv[1])
e = Elf(str(path))
raw = e.data
if raw[4:6] != b"\x01\x01" or struct.unpack_from("<H", raw, 18)[0] != 40:
    raise SystemExit("expected little-endian ELF32 ARM")
if struct.unpack_from("<H", raw, 16)[0] != 2:
    raise SystemExit("expected executable")
symbols = {name: value for name, value, *_ in e.symbols()}
phoff = struct.unpack_from("<I", raw, 28)[0]
phsize, phnum = struct.unpack_from("<HH", raw, 42)
segments = [struct.unpack_from("<8I", raw, phoff + i * phsize) for i in range(phnum)]
if any(ph[0] == 3 for ph in segments):
    raise SystemExit("expected static executable without PT_INTERP")
for section_name, end_name, expected_type in (
    ("game_data", "__rgds_zc_data_page_end", SHT_PROGBITS),
    ("game_bss", "__rgds_zc_bss_page_end", SHT_NOBITS),
):
    matches = [s for s in e.sections if s.name == section_name]
    if len(matches) != 1:
        raise SystemExit(f"missing or duplicate {section_name}")
    s = matches[0]
    lo = s.addr
    hi = lo + s.size
    stop = symbols.get("__stop_" + section_name, -1)
    if (s.type != expected_type or not s.size or s.flags & (SHF_ALLOC | SHF_WRITE | SHF_EXEC) !=
            (SHF_ALLOC | SHF_WRITE) or lo % 4096 or hi % 4096 or
            not 0x80400000 <= lo < hi <= 0x81000000 or
            symbols.get("__start_" + section_name) != lo or
            not lo <= stop <= hi or symbols.get(end_name) != hi):
        raise SystemExit(f"unsafe section layout: {section_name}")
    for other in e.sections:
        if other.idx != s.idx and other.flags & SHF_ALLOC and other.size and (
            lo < other.addr + other.size and other.addr < hi
        ):
            raise SystemExit(f"{section_name} overlaps {other.name}")
    if not any(ph[0] == 1 and ph[2] <= lo and hi <= ph[2] + ph[5] and
               ph[6] & 7 == 6 for ph in segments):
        raise SystemExit(f"{section_name} not fully in a writable, non-executable PT_LOAD")
    print(f"{section_name}: {lo:08x}..{hi:08x}, {s.size} isolated bytes, {stop-lo} content bytes")
print("isolated layout passed; this is not a runtime remap test")
