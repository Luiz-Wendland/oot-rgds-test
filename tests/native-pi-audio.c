#define _POSIX_C_SOURCE 200809L
/* Exercise the actual generated audio admission helper and native PI worker.
 * Uses a synthetic byte-pattern cart, not Nintendo data or generated assets. */
#include <assert.h>
#include <signal.h>
#include <stdio.h>
#include <string.h>
#include <sys/resource.h>
#include <time.h>
#include <unistd.h>

#include "audio.h"
#include "array_count.h"
#include "os_hw.h"
#include "native_dma.h"

AudioContext gAudioCtx;

extern DmaHandler sDmaHandler;
int os_hw_pi_pending(void);
s32 AudioLoad_Dma(OSIoMesg*, u32, s32, u32, void*, u32, OSMesgQueue*, s32, const char*);
void* AudioLoad_DmaSampleData(u32, u32, s32, u8*, s32);

static unsigned char cart[0x30000 + OOT_NATIVE_CART_TRAILER];
static unsigned char dst[0x10040];

static s32 refuse(OSPiHandle* h, OSIoMesg* io, s32 direction)
{
    assert(h == gAudioCtx.cartHandle && io && direction == OS_READ);
    return -1;
}

static void init(void)
{
    const struct rlimit no_core = {0, 0};
    assert(setrlimit(RLIMIT_CORE, &no_core) == 0);
    alarm(5);
    os_platform_init();
    for (size_t i = 0; i < sizeof cart; ++i)
        cart[i] = (unsigned char)(11u * i + (i >> 9));
    os_hw_rom_set_memory(cart, sizeof cart);
    gAudioCtx.cartHandle = osCartRomInit();
}

static void full_slot_cache_still_reads(void)
{
    SampleDma dma = {0};
    u8 index = 0;
    dma.ramAddr = cart + 0x100;
    dma.devAddr = 0x100;
    dma.size = 32;
    dma.ttl = 1;
    gAudioCtx.sampleDmas = &dma;
    gAudioCtx.sampleDmaCount = 1;
    gAudioCtx.sampleDmaListSize1 = 1;
    gAudioCtx.curAudioFrameDmaCount = ARRAY_COUNT(gAudioCtx.curAudioFrameDmaIoMsgBuf);
    assert(AudioLoad_DmaSampleData(0x108, 8, 0, &index, MEDIUM_CART) == cart + 0x108);
    gAudioCtx.sampleDmaReuseQueue1RdPos = 0;
    gAudioCtx.sampleDmaReuseQueue1WrPos = 1;
    /* No descriptor, no newly reserved cache entry, no speculative completion. */
    assert(AudioLoad_DmaSampleData(0x400, 8, 0, &index, MEDIUM_CART) == NULL);
    assert(gAudioCtx.sampleDmaReuseQueue1RdPos == 0);
    assert(gAudioCtx.curAudioFrameDmaCount == ARRAY_COUNT(gAudioCtx.curAudioFrameDmaIoMsgBuf));
    gAudioCtx.sampleDmas = NULL;
}

int main(int argc, char** argv)
{
    init();
    OSMesgQueue q;
    OSMesg buf[1], completion = NULL;
    OSIoMesg request = {0};
    osCreateMesgQueue(&q, buf, 1);
    if (argc == 2 && !strcmp(argv[1], "admission")) {
        sDmaHandler = refuse;
        AudioLoad_Dma(&request, OS_MESG_PRI_NORMAL, OS_READ, 0x200, dst, 32, &q, MEDIUM_CART, "fixture");
        assert(!"returned from rejected audio DMA");
    }
    if (argc == 2 && !strcmp(argv[1], "completion")) {
        assert(osSendMesg(&q, (OSMesg)1, OS_MESG_NOBLOCK) == 0);
        assert(AudioLoad_Dma(&request, OS_MESG_PRI_NORMAL, OS_READ, 0x200, dst, 32, &q, MEDIUM_CART, "fixture") == 0);
        while (os_hw_pi_pending())
            nanosleep(&(const struct timespec){0, 1000000}, NULL);
        (void)osRecvMesg(&q, &completion, OS_MESG_NOBLOCK);
        assert(!"accepted lost completion went unreported");
    }
    full_slot_cache_still_reads();

    /* Invalid PI submissions own neither mutable metadata nor completion. */
    request.hdr.type = 0x1234;
    request.hdr.retQueue = &q;
    assert(osEPiStartDma(gAudioCtx.cartHandle, &request, OS_READ) != 0);
    assert(request.hdr.type == 0x1234 && request.piHandle == NULL);
    assert(osRecvMesg(&q, &completion, OS_MESG_NOBLOCK) == -1);

    const uint64_t reads_before = os_hw_stats()->dma_reads;
    memset(dst, 0xDD, sizeof dst);
    assert(AudioLoad_Dma(&request, OS_MESG_PRI_NORMAL, OS_READ, 0x200, dst, 17, &q, MEDIUM_CART, "fixture") == 0);
    assert(request.size == 32);
    /* Sample bytes are already valid as soon as the small request succeeds. */
    assert(!memcmp(dst, cart + 0x200, 32) && dst[32] == 0xDD);
    assert(osRecvMesg(&q, &completion, OS_MESG_BLOCK) == 0 && completion == (OSMesg)&request);
    assert(osRecvMesg(&q, &completion, OS_MESG_NOBLOCK) == -1);

    /* Size over the fast path: destination valid after exactly one message. */
    assert(AudioLoad_Dma(&request, OS_MESG_PRI_HIGH, OS_READ, 0x8000, dst, sizeof dst, &q, MEDIUM_CART, "fixture") == 0);
    assert(osRecvMesg(&q, &completion, OS_MESG_BLOCK) == 0 && completion == (OSMesg)&request);
    assert(!memcmp(dst, cart + 0x8000, sizeof dst));
    assert(osRecvMesg(&q, &completion, OS_MESG_NOBLOCK) == -1);

    /* A last legitimate read during the PreNMI cutoff may still need a reply. */
    gAudioCtx.resetTimer = 17;
    assert(AudioLoad_Dma(&request, OS_MESG_PRI_NORMAL, OS_READ, 0x3200, dst, 32, &q, MEDIUM_CART, "fixture") == 0);
    assert(osRecvMesg(&q, &completion, OS_MESG_BLOCK) == 0 && completion == (OSMesg)&request);
    assert(!memcmp(dst, cart + 0x3200, 32));
    assert(osRecvMesg(&q, &completion, OS_MESG_NOBLOCK) == -1);
    assert(os_hw_stats()->dma_reads == reads_before + 3);
    puts("native audio PI admission, cache pressure and once-only completion passed");
    return 0;
}
