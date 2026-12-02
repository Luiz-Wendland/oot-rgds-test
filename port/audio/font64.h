#ifndef OOT_FONT64_H
#define OOT_FONT64_H
#include <stdint.h>
#include <stddef.h>
/* Native graph matching the LP64 game field layouts, not a ROM struct.
 * The decoder is independent of the live audio cache until allocation,
 * eviction, DMA and preload ownership have been adapted. */
typedef struct {uint32_t start,end,count;uint8_t reserved[4];int16_t state[16];} Font64Loop;
typedef struct {int32_t order,predictors;int16_t coefficients[1];} Font64Book;
typedef struct {uint32_t flags;uint8_t *sampleAddr;Font64Loop *loop;Font64Book *book;} Font64Sample;
typedef struct {Font64Sample *sample;float tuning;} Font64Tuned;
typedef struct {uint8_t relocated,lo,hi,decay;const uint8_t *envelope;Font64Tuned low,normal,high;} Font64Instrument;
typedef struct {uint8_t decay,pan,relocated;Font64Tuned tuned;const uint8_t *envelope;} Font64Drum;
typedef struct {Font64Tuned tuned;} Font64Sfx;
typedef struct {
    Font64Instrument **instruments;Font64Drum **drums;Font64Sfx *sfx;
    unsigned num_instruments,num_drums,num_sfx,sample_count;
    size_t used;
} Font64View;
/* Caller owns sample-bank address/medium resolution. A returned value may
 * be a native RAM pointer or the runtime's explicit cartridge address.
 * The decoder never dereferences the sample-bank address. */
typedef int (*Font64Resolve)(void *user,unsigned bank,uint32_t offset,uint32_t size,
                            uintptr_t *address,unsigned *medium);
/* Arena must be 8-byte aligned and separate from wire; entire graph and
 * original BE envelope storage live there. On failure out is zero;
 * discard the arena's partial contents. */
int font64_decode(const void *wire,size_t bytes,unsigned instruments,unsigned drums,unsigned sfx,
                  void *arena,size_t capacity,Font64Resolve resolve,void *user,Font64View *out);
#endif
