#!/usr/bin/env python3
"""Native scene command layout and cartridge DMA entry conversion.

SceneCmd is a native union in the port; its scalar and pointer payloads
must agree at offset 8 on LP64. Gfx and raw cartridge DMA entries are still
fixed-width guest records, not native pointer arrays.
"""
import argparse
import re
from pathlib import Path

def replace(text, old, new):
    if text.count(old)!=1:
        raise ValueError(f"native asset patch anchor: {old!r}")
    return text.replace(old,new,1)

def patch_scene(text):
    # Use a pointer-width base field for the common initializer. All
    # pointer-bearing variants already align their payload at 8.
    text=replace(text,"/* 0x04 */ u32 data2;\n} SCmdBase;",
                 "/* LP64 payload */ uintptr_t data2;\n} SCmdBase;")
    for field in ("keepObjectId","gpFlag2","area"):
        text=replace(text,"/* 0x04 */ u32 "+field+";",
                     "/* LP64 payload */ u32 "+field+" __attribute__((aligned(8)));")
    text=replace(text,"/* 0x04 */ u32 data2;\n} SCmdEndMarker;",
                 "/* LP64 payload */ u32 data2 __attribute__((aligned(8)));\n} SCmdEndMarker;")
    # Byte field overlays need the same start offset as the union base.
    for name, before, after in (("SCmdWindSettings",2,6),("SCmdTimeSettings",2,6),
        ("SCmdSkyboxSettings",2,6),("SCmdSkyboxDisables",2,6),
        ("SCmdSoundSettings",4,8),("SCmdEchoSettings",5,9)):
        pattern=r"(typedef struct "+name+r" \{.*?)(char pad\["+str(before)+r"\])(.*?\} "+name+r";)"
        text,n=re.subn(pattern,lambda m:m[1]+"char pad["+str(after)+"]"+m[3],text,flags=re.S)
        if n!=1:
            raise ValueError("unexpected scene overlay "+name)
    # Cutscene commands elsewhere continue using their original u32 macro.
    if "CMD_PTR(" not in text:
        raise ValueError("no scene pointer initializer")
    text=text.replace("CMD_PTR(","(uintptr_t)(")
    return text

def patch_room(text):
    # Keep the segmented texture word for the RSP. Only the CPU JPEG
    # decoder receives SEGMENTED_TO_VIRTUAL(tex). Reject unrepresentable
    # host addresses before decoding or emitting any display-list data.
    text=replace(text, "    uObjBg* bg;\n\n    Room_DecodeJpeg(SEGMENTED_TO_VIRTUAL(tex));",
                 "    uObjBg* bg;\n    u32 imageAddress = OOT_DYNAMIC_GUEST(tex);\n\n"
                 "    Room_DecodeJpeg(SEGMENTED_TO_VIRTUAL(tex));")
    return replace(text, "    bg->b.imagePtr = tex;", "    bg->b.imagePtr = imageAddress;")

def patch_dma_source(text):
    text=replace(text,'#include "dma.h"','#include "dma.h"\n#include "native_dma.h"\nextern const u32 gPortDmaEntries;')
    text=replace(text,
        """    DmaMgr_DmaRomToRam((uintptr_t)_dmadataSegmentRomStart, _dmadataSegmentStart,
                       (u32)(_dmadataSegmentRomEnd - _dmadataSegmentRomStart));""",
        """    {
        size_t wireBytes = _dmadataSegmentRomEnd - _dmadataSegmentRomStart;
        if (wireBytes > (size_t)gPortDmaEntries * sizeof(DmaEntry) ||
            DmaMgr_DmaRomToRam((uintptr_t)_dmadataSegmentRomStart, gDmaDataTable, wireBytes) != 0 ||
            !port_dma_native_expand(gDmaDataTable, wireBytes, gPortDmaEntries))
            port_dma_native_fatal();
    }""")
    # Expanded rows must never route an absent or stale VROM request
    # through the old uncompressed fallback. Keep direct physical audio
    # reads in DmaMgr_DmaRomToRam; they do not use this lookup.
    text=replace(text,
        "            // Found the region this request falls into",
        """            // Found the region this request falls into
            if (iter->romStart == 0xFFFFFFFFu || iter->romEnd != 0 ||
                size > iter->file.vromEnd - vrom)
                port_dma_native_fatal_read(vrom, size);
""")
    text=replace(text,
        "                DmaMgr_DmaRomToRam(iter->romStart + vrom - iter->file.vromStart, ram, size);",
        """                if (DmaMgr_DmaRomToRam(iter->romStart + vrom - iter->file.vromStart, ram, size) != 0)
                    port_dma_native_fatal_read(vrom, size);""")
    text=replace(text,
        "        // Requested region was not found in the filesystem",
        """        // Requested region was not found in the filesystem
        /* An old moved VROM address must not silently read stale ARM32
         * bytes. Explicit physical audio reads use their own DMA path. */
        port_dma_native_fatal_read(vrom, size);""")
    return text

def patch_dma_table(text):
    return replace(text,"// Additional padding?",
        "const u32 gPortDmaEntries = sizeof(gDmaDataTable) / sizeof(gDmaDataTable[0]);\n\n// Additional padding?")

def apply(oot,tree):
    edits={"include/scene.h":patch_scene,"src/boot/z_std_dma.c":patch_dma_source,
           "src/dmadata/dmadata.c":patch_dma_table,
           "src/code/z_room.c":patch_room}
    pending={}
    for rel,transform in edits.items():
        p=tree/rel
        pending[p]=transform((p if p.is_file() else oot/rel).read_text())
    for p,text in pending.items():
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(text)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("oot",type=Path)
    p.add_argument("tree",type=Path)
    a=p.parse_args()
    oot,tree=a.oot.resolve(),a.tree.resolve()
    if tree==oot or tree.is_relative_to(oot):
        p.error("private generated tree outside donor required")
    apply(oot,tree)
