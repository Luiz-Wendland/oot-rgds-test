#include "native_dma.h"
#include <stdio.h>
#include <string.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"DMA line %d: %s\n",__LINE__,#x);return 1;}}while(0)
static void put(uint8_t *p,uint32_t v){p[0]=v;p[1]=v>>8;p[2]=v>>16;p[3]=v>>24;}
int main(void){
    NativeDmaEntry table[5];uint8_t *p=(uint8_t*)table;
    memset(table,0,sizeof table);
    put(p,0x100);put(p+4,0x200);put(p+8,0x300);
    put(p+16,0x200);put(p+20,0x300);put(p+24,0xffffffff);put(p+28,0xffffffff);
    put(p+32,0x300);put(p+36,0x400);put(p+40,0x900);
    uint8_t original[64];memcpy(original,p,64);
    CHECK(!port_dma_native_expand(table,64,3));
    CHECK(!memcmp(original,p,64));
    CHECK(port_dma_native_expand(table,64,5));
    CHECK(table[0].vromEnd==0x200&&table[0].romStart==0x300);
    CHECK(table[1].romStart==UINT32_MAX&&table[1].romEnd==UINT32_MAX);
    CHECK(table[2].vromStart==0x300&&table[2].romStart==0x900&&!table[3].vromEnd);
    memcpy(p,original,64);put(p+28,0);
    CHECK(!port_dma_native_expand(table,64,5));CHECK(p[0]==0&&p[1]==1);
    CHECK(port_dma_native_range(0,64,96));
    CHECK(port_dma_native_range(64,0,96));
    CHECK(!port_dma_native_range(64,1,96));
    CHECK(!port_dma_native_range(UINTPTR_MAX,1,96));
    CHECK(!port_dma_native_range(1,SIZE_MAX,96));
    CHECK(!port_dma_native_range(0,1,OOT_NATIVE_CART_LIMIT+1u));
    CHECK(!port_dma_native_range(0,1,31));
    puts("Native DMA table expansion and bounds passed");return 0;
}
