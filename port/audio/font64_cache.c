#include "font64_cache.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

uint32_t font64_cache_size(uint32_t n){
    if(n<8||n>0x100000u)return 0;
    return ((n+15u)&~15u)*FONT64_CACHE_SCALE;
}
static int resolve(void *u,unsigned bank,uint32_t off,uint32_t size,uintptr_t *address,unsigned *medium){
    const Font64Bank *b=u;
    if(bank>=2||!b[bank].present||b[bank].medium>3||
       off>b[bank].size||size>b[bank].size-off||
       b[bank].base>UINT32_MAX||off>UINT32_MAX-b[bank].base||
       size>UINT32_MAX-(b[bank].base+off))return 0;
    /* Acmd remains an 8-byte guest command even on LP64. */
    *address=b[bank].base+off;*medium=b[bank].medium;return 1;
}
int font64_cache_decode(void *allocation,size_t capacity,uint32_t n,
                        unsigned instruments,unsigned drums,unsigned sfx,
                        const Font64Bank banks[2],Font64View *view){
    if(!view)return 0;
    memset(view,0,sizeof *view);
    uint32_t need=font64_cache_size(n),raw=(n+15u)&~15u;
    if(!allocation||((uintptr_t)allocation&15u)||!banks||!need||capacity<need)return 0;
    /* Only the first raw bytes have been loaded by DMA. The graph is
     * constructed in the reserved tail without overwriting those bytes. */
    return font64_decode(allocation,n,instruments,drums,sfx,
                         (uint8_t*)allocation+raw,need-raw,resolve,(void*)banks,view);
}
void font64_fatal(unsigned id,const char *reason){
    fprintf(stderr,"[arm64-audio] font=%u: %s; stop native bring-up\n",id,reason);
    abort();
}
