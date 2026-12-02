#!/usr/bin/env python3
"""Static AArch64 address budget checks with actual linked fixtures."""
from pathlib import Path
import subprocess
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from native_memory import inspect
with tempfile.TemporaryDirectory() as td:
    d=Path(td);src=d/"fixture.c"
    for size,expect in ((4096,True),(13*1024*1024,False)):
        src.write_text(f"volatile unsigned char data[{size}]; void _start(void){{data[0]=1;for(;;){{}}}}\n")
        exe=d/"test.elf"
        subprocess.run(["aarch64-linux-gnu-gcc","-nostdlib","-static","-no-pie","-Wl,-e,_start",
                        "-Wl,-Ttext-segment=0x80400000",str(src),"-o",str(exe)],check=True)
        report=inspect(exe)
        assert report["fits"]==expect,report
        assert report["load_count"]>=1 and report["remaining_bytes"]<12*1024*1024
        assert any(s["name"]==".bss" and s["bytes"]>=size for s in report["largest_sections"])
print("AArch64 static memory budget fixture passed")
