"""Read native static memory budgets before Gfx fixups or first boot."""
import struct
from elfmini import Elf, SHF_ALLOC

GUEST_START=0x80400000
GUEST_END=0x81000000

def inspect(path, allow_local=False):
    e=Elf(path)
    if e.bits!=64 or e.e!="<" or struct.unpack_from("<HH",e.data,16)!=(2,183):
        raise ValueError("expected AArch64 static ELF64 executable")
    if allow_local:
        from native_local import require_local_executable
        require_local_executable(path)
    off=struct.unpack_from("<Q",e.data,32)[0]
    stride,count=struct.unpack_from("<HH",e.data,54)
    if stride<56 or not count or off+stride*count>len(e.data):
        raise ValueError("invalid ELF program headers")
    loads=[]
    for i in range(count):
        kind,flags,offset,addr,_,filesz,memsz,align=struct.unpack_from("<IIQQQQQQ",e.data,off+i*stride)
        if kind==3 and not allow_local:
            raise ValueError("native executable unexpectedly has an interpreter")
        if kind==1:
            loads.append({"start":addr,"end":addr+memsz,"file_bytes":filesz,"memory_bytes":memsz,
                          "flags":flags,"file_range_valid":filesz<=memsz and (not filesz or offset+filesz<=len(e.data))})
    if not loads:
        raise ValueError("no native loadable segments")
    high=max(x["end"] for x in loads)
    low=min(x["start"] for x in loads)
    sections=sorted(({"name":s.name,"bytes":s.size} for s in e.sections if s.flags&SHF_ALLOC and s.size),
                    key=lambda x:x["bytes"],reverse=True)
    return {"window_bytes":GUEST_END-GUEST_START,"static_span_bytes":high-low,
            "remaining_bytes":GUEST_END-high,"load_count":len(loads),"loads":loads,
            "largest_sections":sections[:20],
            "fits":low>=GUEST_START and high<=GUEST_END and all(x["file_range_valid"] for x in loads)}
