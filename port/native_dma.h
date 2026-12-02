#ifndef OOT_NATIVE_DMA_H
#define OOT_NATIVE_DMA_H
#include <stddef.h>
#include <stdint.h>
/* The cartridge DMA table is always four LE u32 words (16 bytes),
 * regardless of the native RomFile and DmaEntry pointer widths. */
typedef struct {uintptr_t vromStart,vromEnd,romStart,romEnd;} NativeDmaEntry;
int port_dma_native_expand(void *table,size_t wire_bytes,size_t entries);
/* Physical cart bytes must be representable by the PI window, excluding
 * the native cart trailer. Use subtraction for bounds checks. */
#define OOT_NATIVE_CART_LIMIT 0x0fc00000u
#define OOT_NATIVE_CART_TRAILER 32u
int port_dma_native_range(uintptr_t start,size_t count,size_t cart_bytes);
void port_dma_native_fatal(void) __attribute__((noreturn));
void port_dma_native_fatal_read(uintptr_t start,size_t count) __attribute__((noreturn));
void port_dma_audio_fatal(const char *stage,uint32_t start,uint32_t count,const char *reason)
    __attribute__((noreturn));
#endif
