import pathlib
import re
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
    notes = subprocess.check_output(["readelf", "-n", sys.argv[1]], text=True)
    expected = re.findall(r"Build ID: ([0-9a-f]{40})\b", notes)
    assert len(expected) == 1, notes
    run = subprocess.run(["qemu-aarch64",sys.argv[1],str(p),hex(crc)],
                         check=True, text=True, capture_output=True)
    assert f"build_id={expected[0]} cart_id=00000000" in run.stderr, run.stderr
    print(run.stdout, end="")
    print("Runtime build ID matches the final executable")
