/* ROM-free check of real donor guS2DInitBg and the guest word boundary. */
#include "stdint.h"
#include "ultra64/ultratypes.h"
#include "ultra64/gbi.h"
#include "ultra64/gs2dex.h"

static u32 guest(uintptr_t address) {
    return OOT_DYNAMIC_GUEST((void*)address);
}

int main(int argc, char** argv) {
    uObjBg bg = {0};
    u64 guard = 0x123456789abcdef0ULL;
    struct { uObjBg descriptor; u64 sentinel; } record = {0};
    u32 segment = 0x03012340u;
    (void)argv;

    /* The negative case must trap, not wrap to the same segmented word. */
    if (argc > 1) {
        volatile uintptr_t high = (uintptr_t)0x103012340ULL;
        return guest(high) == segment ? 90 : 91;
    }
    if (guest(segment) != segment || guest(0xffffffffu) != 0xffffffffu)
        return 1;
    record.sentinel = guard;
    record.descriptor.b.imagePtr = guest(segment);
    record.descriptor.b.imageW = 320 * 4;
    record.descriptor.b.imageH = 240 * 4;
    record.descriptor.b.frameW = 320 * 4;
    record.descriptor.b.frameH = 240 * 4;
    record.descriptor.b.imageFmt = G_IM_FMT_RGBA;
    record.descriptor.b.imageSiz = G_IM_SIZ_16b;
    record.descriptor.b.imageLoad = G_BGLT_LOADTILE;
    guS2DInitBg(&record.descriptor);
    if (record.descriptor.b.imagePtr != segment ||
        record.descriptor.b.imageFmt != G_IM_FMT_RGBA ||
        record.descriptor.b.imageSiz != G_IM_SIZ_16b ||
        record.descriptor.b.tmemW != 83 ||
        record.descriptor.b.tmemH != 24 ||
        record.descriptor.b.tmemSizeW != 160 ||
        record.descriptor.b.tmemLoadSH != 3840 ||
        record.descriptor.b.tmemLoadTH != 23 ||
        record.sentinel != guard)
        return 2;
    record.descriptor.b.imageLoad = G_BGLT_LOADBLOCK;
    guS2DInitBg(&record.descriptor);
    if (record.descriptor.b.imagePtr != segment ||
        record.descriptor.b.tmemW != 80 ||
        record.descriptor.b.tmemH != 24 ||
        record.descriptor.b.tmemSize != 3840 ||
        record.sentinel != guard)
        return 3;

    /* The scaled view aliases exactly the same guest address and flags. */
    bg.b.imagePtr = guest(segment);
    bg.b.imageFmt = G_IM_FMT_CI;
    bg.b.imageSiz = G_IM_SIZ_8b;
    bg.b.imageFlip = G_BG_FLAG_FLIPS;
    bg.s.scaleW = bg.s.scaleH = 1024;
    if (bg.s.imagePtr != segment || bg.s.imageFmt != G_IM_FMT_CI ||
        bg.s.imageSiz != G_IM_SIZ_8b || bg.s.imageFlip != G_BG_FLAG_FLIPS ||
        bg.s.scaleW != 1024 || bg.s.scaleH != 1024)
        return 4;
    return 0;
}
