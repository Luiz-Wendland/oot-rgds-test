#!/usr/bin/env python3
"""Give each native audio DMA either a real completion or an explicit failure.

Only the disposable LP64 source tree is patched. The ROM readers, mixer, AI
buffer cadence, cache layout and ALSA remain unchanged.
"""
import argparse
from pathlib import Path


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"unexpected native audio DMA patch anchor: {old!r}")
    return text.replace(old, new, 1)


def apply(tree):
    load = tree / "src/audio/internal/load.c"
    text = load.read_text()
    text = replace(text, '#include "audio.h"', '#include "audio.h"\n#include "native_dma.h"')
    # Cache hits do not need a new descriptor. Check both arrays before
    # removing a cache buffer from either reuse queue for a fresh request.
    text = replace(
        text,
        "    if (arg2 != 0 || *dmaIndexRef >= gAudioCtx.sampleDmaListSize1) {",
        """    const s32 dmaSaturated = gAudioCtx.curAudioFrameDmaCount < 0 ||
        gAudioCtx.curAudioFrameDmaCount >= ARRAY_COUNT(gAudioCtx.curAudioFrameDmaIoMsgBuf) ||
        gAudioCtx.curAudioFrameDmaCount >= ARRAY_COUNT(gAudioCtx.curAudioFrameDmaMsgBuf);

    if (arg2 != 0 || *dmaIndexRef >= gAudioCtx.sampleDmaListSize1) {""",
    )
    text = replace(text, "            // Allocate a DMA from reuse queue 2, unless full.",
                   "            if (dmaSaturated) return NULL;\n            // Allocate a DMA from reuse queue 2, unless full.")
    text = replace(text, "        if (gAudioCtx.sampleDmaReuseQueue1RdPos == gAudioCtx.sampleDmaReuseQueue1WrPos) {",
                   "        if (dmaSaturated || gAudioCtx.sampleDmaReuseQueue1RdPos == gAudioCtx.sampleDmaReuseQueue1WrPos) {")
    text = replace(
        text,
        """    AudioLoad_Dma(&gAudioCtx.curAudioFrameDmaIoMsgBuf[gAudioCtx.curAudioFrameDmaCount++], OS_MESG_PRI_NORMAL, OS_READ,
                  dmaDevAddr, dma->ramAddr, transfer, &gAudioCtx.curAudioFrameDmaQueue, medium, "SUPERDMA");""",
        """    AudioLoad_Dma(&gAudioCtx.curAudioFrameDmaIoMsgBuf[gAudioCtx.curAudioFrameDmaCount], OS_MESG_PRI_NORMAL, OS_READ,
                  dmaDevAddr, dma->ramAddr, transfer, &gAudioCtx.curAudioFrameDmaQueue, medium, "SUPERDMA");
    gAudioCtx.curAudioFrameDmaCount++; /* Only a successful admission owns a completion. */""",
    )
    start = "OSMesgQueue* reqQueue, s32 medium, UNUSED const char* dmaFuncType) {"
    before = """    OSPiHandle* handle;

    if (gAudioCtx.resetTimer > 16) {
        return -1;
    }

    switch (medium) {
        case MEDIUM_CART:
            handle = gAudioCtx.cartHandle;
            break;

        case MEDIUM_DISK_DRIVE:
            // driveHandle is uninitialized and corresponds to stubbed-out disk drive support.
            // SM64 Shindou called osDriveRomInit here.
            handle = gAudioCtx.driveHandle;
            break;

        default:
            return 0;
    }

    if ((size % 0x10) != 0) {
        size = ALIGN16(size);
    }"""
    after = """    OSPiHandle* handle = gAudioCtx.cartHandle;

    /* Native audio is cartridge-only. Returning without a completion leaves
     * stock callers waiting or using bytes as if the copy finished. On reset,
     * keep servicing real requests created by the last synthesis/load pass;
     * AudioThread_Update already stops new synthesis at the PreNMI cutoff. */
    if (medium != MEDIUM_CART || direction != OS_READ || handle == NULL ||
        mesg == NULL || reqQueue == NULL || ramAddr == NULL ||
        size == 0 || size > UINT32_MAX - 15u || sDmaHandler == NULL) {
        port_dma_audio_fatal(dmaFuncType, devAddr, size, "invalid cartridge request");
    }
    size = ALIGN16(size);"""
    text = replace(text, start + "\n" + before,
                   start.replace("UNUSED ", "") + "\n" + after)
    text = replace(
        text,
        """    sDmaHandler(handle, mesg, direction);
    return 0;""",
        """    if (sDmaHandler(handle, mesg, direction) != 0) {
        port_dma_audio_fatal(dmaFuncType, devAddr, size, "PI request not admitted");
    }
    return 0;""",
    )
    load.write_text(text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path)
    apply(parser.parse_args().tree)
