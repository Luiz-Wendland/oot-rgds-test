#ifndef OOT_FONT64_CACHE_H
#define OOT_FONT64_CACHE_H
#include "font64.h"
/* Raw ROM DMA and the expanded graph share ONE original audio cache
 * allocation. Eviction/reset therefore release them together. */
#define FONT64_CACHE_SCALE 6u
#define FONT64_HEAP_BYTES 0x200000u
typedef struct {
    uintptr_t base;
    uint32_t size;
    unsigned medium;
    int present;
} Font64Bank;
uint32_t font64_cache_size(uint32_t wire_bytes);
int font64_cache_decode(void *allocation,size_t capacity,uint32_t wire_bytes,
                        unsigned instruments,unsigned drums,unsigned sfx,
                        const Font64Bank banks[2],Font64View *view);
void font64_fatal(unsigned id,const char *reason) __attribute__((noreturn));
#endif
