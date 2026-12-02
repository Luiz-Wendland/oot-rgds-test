import pathlib
import struct
import subprocess
import sys
import tempfile
import zlib
with tempfile.TemporaryDirectory() as d:
    p=pathlib.Path(d)/"oot64.cart"
    data=bytes(range(256))*4
    crc=zlib.crc32(data)&0xffffffff
    p.write_bytes(data+struct.pack("<16sIIII",b"OOT64-CART-v1",1,len(data)+32,crc,0))
    subprocess.run(["qemu-aarch64",sys.argv[1],str(p),hex(crc)],check=True)
