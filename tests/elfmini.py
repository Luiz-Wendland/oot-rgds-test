"""Check ELF32/64 reading against actual relocatable objects, no ROM."""
import argparse
import pathlib
import shlex
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from elfmini import Elf, SHT_NOBITS

parser = argparse.ArgumentParser()
parser.add_argument("--cc32", default="gcc -m32")
parser.add_argument("--cc64", default="aarch64-linux-gnu-gcc")
args = parser.parse_args()
source = """
extern unsigned char target;
unsigned char *abi_pointer = &target;
unsigned char abi_bss[19];
const unsigned char abi_bytes[3] = {1, 2, 3};
"""
with tempfile.TemporaryDirectory(prefix="oot-elf-test-") as tmp:
    tmp = pathlib.Path(tmp)
    c = tmp / "test.c"
    c.write_text(source)
    for bits, cc in ((32, args.cc32), (64, args.cc64)):
        obj = tmp / f"test{bits}.o"
        subprocess.run(shlex.split(cc) + ["-fno-common", "-fno-pic", "-c", str(c), "-o", str(obj)], check=True)
        elf = Elf(obj)
        assert elf.bits == bits
        symbols = {s[0]: s for s in elf.symbols()}
        _, value, size, _, _, sec = symbols["abi_pointer"]
        assert size == bits // 8
        assert value in elf.relocs_for(elf.sections[sec])
        _, value, size, _, _, sec = symbols["abi_bytes"]
        assert size == 3 and elf.section_bytes(elf.sections[sec])[value:value+size] == b"\x01\x02\x03"
        _, _, size, _, _, sec = symbols["abi_bss"]
        assert size == 19 and elf.sections[sec].type == SHT_NOBITS
        assert not any(elf.section_bytes(elf.sections[sec]))
        print(f"ELF{bits}: symbols, relocations, bytes and NOBITS passed")
