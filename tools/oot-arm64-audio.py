#!/usr/bin/env python3
"""Connect LP64 soundfont decoding to the original cache and DMA paths.

Apply only to a disposable generated source tree. Keep the original audio
thread, sequence parser, sample bank cache and on-demand DMA. The optional
sample-preload queue is disabled for initial native boot because its raw
sample pointers can outlive eviction; this is not mute or dummy audio.
"""
import argparse
import re
from pathlib import Path

def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"unexpected native audio patch anchor: {old!r}")
    return text.replace(old, new, 1)

def section(text, start, next_doc, transform):
    a = text.index(start)
    b = text.index(next_doc, a + len(start))
    return text[:a] + transform(text[a:b]) + text[b:]

def allocation(body):
    body = replace(body, "    u32 size;\n", "    u32 size, allocSize;\n")
    body = replace(body, "        size = ALIGN16(size);\n",
        """        allocSize = tableType == FONT_TABLE ? font64_cache_size(size) : ALIGN16(size);
        if (!allocSize) return NULL;
        size = ALIGN16(size); /* DMA only the original wire bytes */
""")
    for old in ("AudioHeap_AllocPermanent(tableType, realId, size)",
                "AudioHeap_AllocCached(tableType, size, CACHE_PERSISTENT, realId)",
                "AudioHeap_AllocCached(tableType, size, CACHE_TEMPORARY, realId)",
                "AudioHeap_AllocCached(tableType, size, CACHE_EITHER, realId)"):
        body = replace(body, old, old.replace("size", "allocSize"))
    return body

def patch_thread_queues(text):
    # Only scalar command payloads are decoded as words. Other queues
    # deliberately carry native pointers and keep their original contract.
    def update(body):
        return replace(replace(replace(body, "    u32 sp4C;", "    OSMesg commandMessage;"),
                               "(OSMesg*)&sp4C", "&commandMessage"),
                       "AudioThread_ProcessCmds(sp4C);",
                       "AudioThread_ProcessCmds((u32)(uintptr_t)commandMessage);")
    def external(body):
        body = replace(body, "    u32 sp1C;", "    OSMesg loadMessage;\n    u32 payload;")
        body = replace(body, "(OSMesg*)&sp1C", "&loadMessage")
        return replace(body, "    *out = sp1C & 0xFFFFFF;\n    return sp1C >> 0x18;",
            "    payload = (u32)(uintptr_t)loadMessage;\n    *out = payload & 0xFFFFFF;\n    return payload >> 0x18;")
    def reset(body):
        body = replace(body, "    s32 specId;", "    OSMesg resetMessage;")
        body = replace(body, "(OSMesg*)&specId", "&resetMessage")
        return replace(body, "gAudioCtx.specId != specId",
                       "gAudioCtx.specId != (s32)(u32)(uintptr_t)resetMessage")
    text = section(text, "AudioTask* AudioThread_UpdateImpl(void) {", "\n}", update)
    text = section(text, "u32 func_800E5E20(u32* out) {", "\n}", external)
    return section(text, "s32 func_800E5EDC(void) {", "\n}", reset)

def patch_load_queues(text):
    def preload(body):
        body = replace(body, "    u32 preloadIndex;", "    OSMesg preloadMessage;\n    u32 preloadIndex;")
        body = replace(body,
            "osRecvMesg(&gAudioCtx.preloadSampleQueue, (OSMesg*)&preloadIndex, OS_MESG_NOBLOCK);",
            "osRecvMesg(&gAudioCtx.preloadSampleQueue, NULL, OS_MESG_NOBLOCK);")
        body = replace(body, "(OSMesg*)&preloadIndex", "&preloadMessage")
        return replace(body, "        preloadIndex >>= 24;",
                       "        preloadIndex = (u32)(uintptr_t)preloadMessage >> 24;")
    def script_load(body):
        body = replace(body, "    u32 sp20;", "    OSMesg scriptMessage;")
        body = replace(body, "(OSMesg*)&sp20", "&scriptMessage")
        return replace(body, "        temp = sp20 >> 24;",
                       "        temp = (u32)(uintptr_t)scriptMessage >> 24;")
    text = section(text, "s32 AudioLoad_ProcessSamplePreloads(s32 resetStatus) {", "\n}", preload)
    return section(text, "void AudioLoad_ProcessScriptLoads(void) {", "\n}", script_load)

def patch_load(text):
    text = patch_load_queues(text)
    text = replace(text, '#include "audio.h"', '#include "audio.h"\n#include "font64_cache.h"')
    anchor = "    AudioLoad_InitTable(gAudioCtx.sequenceTable,"
    text = replace(text, anchor, """    extern void Port_InitSequenceTable(void);
    extern void Port_InitSoundFontTable(void);
    extern void Port_InitSampleBankTable(void);
    Port_InitSequenceTable();
    Port_InitSoundFontTable();
    Port_InitSampleBankTable();
""" + anchor)
    text = section(text, "void* AudioLoad_SyncLoad(u32 tableType, u32 id, s32* didAllocate) {",
                   "/**", allocation)
    text = section(text, "void* AudioLoad_AsyncLoadInner(s32 tableType, s32 id, s32 nChunks, s32 retData, OSMesgQueue* retQueue) {",
                   "/**", allocation)
    # Keep invalid/unavailable bank records zero-initialized. Treat the
    # original signed 32-bit base as its unsigned guest address.
    start = text.index("void AudioLoad_RelocateFont(s32 fontId, SoundFontData* fontDataStartAddr, SampleBankRelocInfo* sampleBankReloc) {")
    end = text.index("\n/**", start)
    text = text[:start] + """static Font64Bank Port_FontBank(s32 id, s32 base, u32 medium) {
    Font64Bank b = {0};
    if (id < 0 || id == 0xFF || id >= gAudioCtx.sampleBankTable->header.numEntries) return b;
    id = AudioLoad_GetRealTableIndex(SAMPLE_TABLE, id);
    if (id < 0 || id >= gAudioCtx.sampleBankTable->header.numEntries) return b;
    b.base = (u32)base;
    b.size = gAudioCtx.sampleBankTable->entries[id].size;
    b.medium = medium;
    b.present = b.size != 0;
    return b;
}

void AudioLoad_RelocateFont(s32 fontId, SoundFontData* fontDataStartAddr, SampleBankRelocInfo* sampleBankReloc) {
    Font64Bank banks[2];
    Font64View view;
    SoundFont* font;
    u32 rawSize, capacity;
    if (fontId < 0 || fontId >= gAudioCtx.soundFontTable->header.numEntries)
        font64_fatal(fontId, "invalid font id");
    font = &gAudioCtx.soundFontList[fontId];
    rawSize = gAudioCtx.soundFontTable->entries[fontId].size;
    capacity = font64_cache_size(rawSize);
    banks[0] = Port_FontBank(sampleBankReloc->sampleBankId1, sampleBankReloc->baseAddr1,
        sampleBankReloc->sampleBankId1 == 0xFF ? MEDIUM_CART : sampleBankReloc->medium1);
    banks[1] = Port_FontBank(sampleBankReloc->sampleBankId2, sampleBankReloc->baseAddr2,
        sampleBankReloc->sampleBankId2 == 0xFF ? MEDIUM_CART : sampleBankReloc->medium2);
    if (!font64_cache_decode(fontDataStartAddr, capacity, rawSize, font->numInstruments > 126 ? 126 : font->numInstruments,
                             font->numDrums, font->numSfx, banks, &view))
        font64_fatal(fontId, "invalid or oversized native soundfont");
    /* ABI of these types is checked against the real donor headers in CI.
     * All graph storage belongs to the same AudioHeap cache entry. */
    font->instruments = (Instrument**)view.instruments;
    font->drums = (Drum**)view.drums;
    font->soundEffects = (SoundEffect*)view.sfx;
    if (font->numInstruments > 126) font->numInstruments = 126;
}

""" + text[end:]
    # A simple font load must still relocate; never expose a raw cache hit
    # as if it contained a native graph.
    text = replace(text, "    AudioLoad_SyncLoad(tableType, fontId, &didAllocate);",
                   "    if (tableType == FONT_TABLE) AudioLoad_SyncLoadFont(fontId);\n    else AudioLoad_SyncLoad(tableType, fontId, &didAllocate);")
    text = replace(text, "    gAudioCtx.numUsedSamples = 0;\n    AudioLoad_RelocateFont(fontId, fontData, sampleBankReloc);",
                   "    gAudioCtx.numUsedSamples = 0;\n    AudioLoad_RelocateFont(fontId, fontData, sampleBankReloc);\n    /* Native graph: use on-demand sample DMA, no pending sample pointers. */")
    # The original routine may be invoked again during an audio reset;
    # bypass only the optional preloads, not real soundfont loading.
    text = replace(text, "void AudioLoad_PreloadSamplesForFont(s32 fontId, s32 async, SampleBankRelocInfo* sampleBankReloc) {",
                   "void AudioLoad_PreloadSamplesForFont(s32 fontId, s32 async, SampleBankRelocInfo* sampleBankReloc) {\n    (void)fontId; (void)async; (void)sampleBankReloc;\n    return; /* initial LP64 runtime uses on-demand sample DMA */")
    text = replace(text, "gAudioCtx.audioHeapSize = gAudioHeapInitSizes.heapSize;", "gAudioCtx.audioHeapSize = sizeof(gAudioHeap);")
    text = replace(text, "    AudioHeap_InitMainPools(gAudioHeapInitSizes.initPoolSize);",
                   "    if (gAudioCtx.audioHeapSize < FONT64_HEAP_BYTES) font64_fatal(0, \"native audio heap too small\");\n    AudioHeap_InitMainPools(gAudioHeapInitSizes.initPoolSize * FONT64_CACHE_SCALE);")
    text = replace(text, "ramAddr = AudioHeap_Alloc(&gAudioCtx.initPool, gAudioHeapInitSizes.permanentPoolSize);",
                   "ramAddr = AudioHeap_Alloc(&gAudioCtx.initPool, gAudioHeapInitSizes.permanentPoolSize * FONT64_CACHE_SCALE);")
    text = replace(text, "AudioHeap_InitPool(&gAudioCtx.permanentPool, ramAddr, gAudioHeapInitSizes.permanentPoolSize);",
                   "AudioHeap_InitPool(&gAudioCtx.permanentPool, ramAddr, gAudioHeapInitSizes.permanentPoolSize * FONT64_CACHE_SCALE);")
    return text

def patch_heap(text):
    text = replace(text, '#include "audio.h"', '#include "audio.h"\n#include "font64_cache.h"')
    # Both the parent split and the child font pool must agree.
    for key in ("persistentFontCacheSize", "temporaryFontCacheSize"):
        old = "spec->" + key
        if text.count(old) != 2:
            raise ValueError(f"unexpected font pool layout: {key}")
        text = text.replace(old, "(" + old + " * FONT64_CACHE_SCALE)")
    return text

def patch_acmd(text):
    # Address fields only. Clear size/volume/mix operands are scalar words.
    sites = {
        "aADPCMdec": "(u32)(s)", "aS8Dec": "(u32)(a2)",
        "aLoadBuffer": "(uintptr_t)(addrSrc)", "aResample": "(u32)(s)",
        "aSaveBuffer": "(uintptr_t)(addrDest)", "aSetLoop": "(u32)(a)",
        "aLoadADPCM": "(u32)d", "aFilter": "(u32)(addr)",
    }
    for name, old in sites.items():
        start = text.index("#define " + name + "(")
        end = text.index("\n\n", start)
        word = "d" if old == "(u32)d" else old.split(")(", 1)[1][:-1]
        block = replace(text[start:end], old, f"Port_AudioAddressWord((uintptr_t)({word}))")
        text = text[:start] + block + text[end:]
    return replace(text, "#define ULTRA64_ABI_H",
        '#define ULTRA64_ABI_H\n\n#include "stdint.h"\nextern u32 Port_AudioAddressWord(uintptr_t address);')

def patch_synthesis(text):
    return replace(text, "sampleAddr = (u32)sample->sampleAddr;",
                   "sampleAddr = Port_AudioAddressWord((uintptr_t)sample->sampleAddr);")

def patch_table(text, table, macro):
    # Absolute linker symbols encode ROM offsets and sizes, not pointers
    # to read. Resolve them at native width before filling the wire table.
    for suffix in ("Start", "Size"):
        text = replace(text, f"(u32)name##_{suffix}", "0")
    signature = re.search(rf"^#define ({macro}\([^\n]+\))", text, re.M)[1]
    ptr = re.search(rf"^#define ({macro}_PTR\([^\n]+\))", text, re.M)
    aliases = f"#define {ptr[1]} i++;\n" if ptr else ""
    undef = f"#undef {macro}_PTR\n" if ptr else ""
    include = re.findall(r'^#include "[^"\n]+_table\.h"$', text, re.M)[-1]
    return text + f"""
void Port_Init{table}Table(void) {{
    unsigned i = 0;
#define {signature} \\
    s{table}TableAll.e[i].romAddr = (u32)(uintptr_t)name##_Start; \\
    s{table}TableAll.e[i].size = (u32)(uintptr_t)name##_Size; \\
    i++;
{aliases}{include}
#undef {macro}
{undef}}}
"""


def apply(oot, tree):
    edits = {
        "src/audio/internal/load.c": patch_load,
        "src/audio/internal/thread.c": patch_thread_queues,
        "src/audio/internal/synthesis.c": patch_synthesis,
        "include/ultra64/abi.h": patch_acmd,
        "src/audio/internal/heap.c": patch_heap,
        "src/buffers/audio_heap.c": lambda s: replace(s,"gAudioHeap[0x38000]","gAudioHeap[0x200000]"),
        "include/buffers.h": lambda s: replace(s,"gAudioHeap[0x38000]","gAudioHeap[0x200000]"),
    }
    for header, table, macro in (
        ("sequence_table", "Sequence", "DEFINE_SEQUENCE"),
        ("soundfont_table", "SoundFont", "DEFINE_SOUNDFONT"),
        ("samplebank_table", "SampleBank", "DEFINE_SAMPLE_BANK"),
    ):
        edits[f"src/audio/tables/{header}.c"] = (
            lambda text, table=table, macro=macro: patch_table(text, table, macro)
        )
    pending = {}
    for rel, transform in edits.items():
        path = tree / rel
        original = path if path.is_file() else oot / rel
        pending[path] = transform(original.read_text())
    for path, data in pending.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("oot", type=Path)
    p.add_argument("tree", type=Path)
    a=p.parse_args()
    oot, tree = a.oot.resolve(), a.tree.resolve()
    if tree == oot or tree.is_relative_to(oot):
        p.error("private generated tree outside donor required")
    apply(oot, tree)
