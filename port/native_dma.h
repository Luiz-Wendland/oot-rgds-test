#ifndef OOT_NATIVE_DMA_H
#define OOT_NATIVE_DMA_H
#include <stddef.h>
#include <stdint.h>
/* The cartridge DMA table is always four LE u32 words (16 bytes),
 * regardless of the native RomFile and DmaEntry pointer widths. */
typedef struct {uintptr_t vromStart,vromEnd,romStart,romEnd;} NativeDmaEntry;
int port_dma_native_expand(void *table,size_t wire_bytes,size_t entries);
void port_dma_native_fatal(void) __attribute__((noreturn));
#endif
