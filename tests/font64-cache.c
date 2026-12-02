#include "font64_cache.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"cache line %d: %s\n",__LINE__,#x);return 1;}}while(0)
static void put(unsigned char *p,uint32_t v){p[0]=v>>24;p[1]=v>>16;p[2]=v>>8;p[3]=v;}
int main(void){
    uint32_t raw=256,n=font64_cache_size(raw);
    CHECK(n==raw*FONT64_CACHE_SCALE&&!font64_cache_size(0)&&!font64_cache_size(UINT32_MAX));
    uint8_t *p=aligned_alloc(16,n+16),copy[256];Font64View v;
    CHECK(p);memset(p,0,n);memset(p+n,0x5a,16);
    put(p+8,64);p[66]=127;put(p+68,160);put(p+80,144);put(p+84,0x3f800000);
    put(p+144,9);put(p+148,8);put(p+152,176);put(p+156,192);
    put(p+176,1);put(p+180,100);put(p+192,2);put(p+196,1);
    memcpy(copy,p,raw);
    Font64Bank banks[2]={{.base=0x123400,.size=64,.medium=2,.present=1},{0}};
    CHECK(font64_cache_decode(p,n,raw,1,0,0,banks,&v));
    CHECK(!memcmp(copy,p,raw));
    CHECK((uint8_t*)v.instruments>=p+raw && (uint8_t*)v.instruments<p+n);
    CHECK(v.instruments[0]->normal.sample->sampleAddr==(void*)(uintptr_t)0x123408);
    for(int i=0;i<16;i++)CHECK(p[n+i]==0x5a);
    CHECK(!font64_cache_decode(p,n-1,raw,1,0,0,banks,&v)&&!v.instruments);
    banks[0].size=16;CHECK(!font64_cache_decode(p,n,raw,1,0,0,banks,&v)&&!v.instruments);
    banks[0].size=64;banks[0].base=0xfffffff8u;
    CHECK(!font64_cache_decode(p,n,raw,1,0,0,banks,&v));
    /* Cache reuse: decode a new graph at the same address, no side allocation
       survives eviction. The new graph reflects the new ROM metadata. */
    banks[0].base=0x567800;CHECK(font64_cache_decode(p,n,raw,1,0,0,banks,&v));
    CHECK(v.instruments[0]->normal.sample->sampleAddr==(void*)(uintptr_t)0x567808);
    free(p);puts("Native soundfont cache: wire DMA, bank bounds and reuse passed");return 0;
}
