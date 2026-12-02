#include "native_dma.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t le32(const uint8_t *p){
    return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
static NativeDmaEntry read_entry(const uint8_t *p){
    NativeDmaEntry v={le32(p),le32(p+4),le32(p+8),le32(p+12)};
    return v;
}
int port_dma_native_expand(void *table,size_t bytes,size_t capacity){
    if(!table||((uintptr_t)table%_Alignof(NativeDmaEntry))||
       !bytes||(bytes&15u)||capacity>SIZE_MAX/sizeof(NativeDmaEntry)||
       bytes>capacity*sizeof(NativeDmaEntry))return 0;
    uint8_t *raw=table;size_t n=0;
    /* Validate the entire logical table before modifying it. */
    for(;n<bytes/16&&n<capacity;n++){
        NativeDmaEntry v=read_entry(raw+16*n);
        if(!v.vromEnd){
            if(v.vromStart||v.romStart||v.romEnd)return 0;
            break;
        }
        if(v.vromEnd<v.vromStart||
           (v.romStart==UINT32_MAX&&v.romEnd!=UINT32_MAX)||
           (v.romStart!=UINT32_MAX&&v.romEnd&&v.romEnd<v.romStart)||
           (v.romStart!=UINT32_MAX&&!v.romEnd&&v.vromEnd-v.vromStart>UINT32_MAX-v.romStart))return 0;
    }
    if(n>=bytes/16||n>=capacity)return 0;
    /* Backward expansion permits exact overlap with the native table. */
    for(size_t i=n+1;i;i--){
        NativeDmaEntry v=read_entry(raw+16*(i-1));
        memcpy(raw+sizeof v*(i-1),&v,sizeof v);
    }
    return 1;
}
int port_dma_native_range(uintptr_t start,size_t count,size_t cart_bytes){
    if(cart_bytes<OOT_NATIVE_CART_TRAILER||cart_bytes>OOT_NATIVE_CART_LIMIT)return 0;
    size_t payload=cart_bytes-OOT_NATIVE_CART_TRAILER;
    return start<=payload&&count<=payload-start;
}
void port_dma_native_fatal_read(uintptr_t start,size_t count){
    fprintf(stderr,"[arm64-dma] invalid native cartridge read: offset=%llx bytes=%zu\n",
            (unsigned long long)start,count);
    abort();
}
void port_dma_native_fatal(void){
    fputs("[arm64-assets] invalid cartridge DMA table; stop native bring-up\n",stderr);
    abort();
}
void port_dma_audio_fatal(const char *stage, uint32_t start, uint32_t count, const char *reason){
    fprintf(stderr,"[arm64-audio] %s DMA failed: %s; offset=%08x bytes=%u\n",
            stage ? stage : "audio",reason,start,count);
    abort();
}
