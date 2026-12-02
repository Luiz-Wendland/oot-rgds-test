#!/usr/bin/env python3
"""AArch64 segment linker + VROM/cart repacking, no copyrighted inputs."""
import pathlib
import runpy
import struct
import subprocess
import sys
import tempfile
import zlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"tools"))
m=runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1]/"tools/oot-arm64-assets.py"))
assert m["parse_spec"]('beginseg\n name "scene"\n include "$(BUILD_DIR)/assets/a.o"\nendseg')=={"scene":["assets/a.o"]}
with tempfile.TemporaryDirectory() as tmp:
    d=pathlib.Path(tmp)
    a=d/"a.c";b=d/"b.c"
    a.write_text("extern unsigned target; unsigned value=7; unsigned long ptr=(unsigned long)&target; unsigned dl[2] __attribute__((aligned(8)))={0xdf000000,0}; static const unsigned long fix[2] __attribute__((used,section(\".oot_gfx_fixups\"),aligned(8)))={(unsigned long)&dl[1],(unsigned long)&target};\n")
    b.write_text("unsigned target=0x12345678;\n")
    for p in (a,b):
        subprocess.run(["aarch64-linux-gnu-gcc","-O0","-fno-pie","-fno-toplevel-reorder","-c",str(p),"-o",str(p.with_suffix(".o"))],check=True)
    ld=["aarch64-linux-gnu-ld"]
    raw,syms,n=m["link_segment"]("scene",0x02000000,[a.with_suffix(".o")],{"target":0x03000000},d,ld,1)
    other,osym,_=m["link_segment"]("room",0x03000000,[b.with_suffix(".o")],{},d,ld,1)
    assert osym["target"]==0x03000000 and struct.unpack_from("<I",other)[0]==0x12345678
    assert struct.unpack_from("<Q",raw,syms["ptr"]-0x02000000)[0]==osym["target"]
    assert struct.unpack_from("<I",raw,syms["dl"]-0x02000000+4)[0]==osym["target"] and n==1
    raw2,syms2,_=m["link_segment"]("scene",0x02000000,[a.with_suffix(".o")],{"target":0x03000100},d,ld,2)
    assert syms==syms2 and struct.unpack_from("<Q",raw2,syms["ptr"]-0x02000000)[0]==0x03000100
    assert struct.unpack_from("<I",raw2,syms["dl"]-0x02000000+4)[0]==0x03000100
    data=bytearray(512)
    data[:4]=b"\x80\x37\x12\x40";data[0x3c:0x40]=b"ZLE\x01"
    rows=[(64,0x100,0x110,256,0),(80,0x110,0x120,272,0)]
    for off,*row in rows:struct.pack_into("<IIII",data,off,*row)
    data.extend(m["TRAILER"].pack(b"OOTMIYOO-CART",2,len(data)+32,1,0))
    cart=d/"base.cart";cart.write_bytes(data)
    data,read=m["read_cart"](cart,64,112)
    assert read==rows
    ranges=m["assign_ranges"](rows,{"scene":(0x100,0x110,len(raw2)),"room":(0x110,0x120,len(other))})
    crc=m["rewrite_cart"](data,rows,[((0x100,0x110),ranges["scene"],raw2),((0x110,0x120),ranges["room"],other)])
    assert crc==zlib.crc32(data[:-32])
    vs,ve,rs,re=struct.unpack_from("<IIII",data,64)
    assert (vs,ve)==ranges["scene"] and data[rs:rs+ve-vs]==raw2 and not re
    assert data[256:288]==bytes(32)
    assert m["TRAILER"].unpack_from(data,len(data)-32)[2:4]==(len(data),crc)
print("Native asset segment linker, cross-relocation, Gfx fixup and cart repack passed")
