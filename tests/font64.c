#include "font64.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"font64 line %d: %s\n",__LINE__,#x);return 1;}}while(0)
static void put(unsigned char *p,uint32_t v){p[0]=v>>24;p[1]=v>>16;p[2]=v>>8;p[3]=v;}
static int resolve(void *u,unsigned bank,uint32_t off,uint32_t size,uintptr_t *address,unsigned *medium){
    unsigned *calls=u;(*calls)++;
    if(bank||off!=0x1234||size!=9)return 0;
    *address=(uintptr_t)UINT64_C(0x100001234);*medium=2;return 1;
}
int main(void){
    unsigned char wire[256]={0};uint64_t arena[512];Font64View v;unsigned calls=0;
    put(wire,32);put(wire+4,36);put(wire+8,64);put(wire+12,96);
    put(wire+32,128);put(wire+36,144);put(wire+40,0x3f800000);
    for(unsigned off=64;off<=96;off+=32){
        wire[off+2]=127;put(wire+off+4,160);put(wire+off+16,144);put(wire+off+20,0x3f800000);
    }
    wire[129]=64;put(wire+132,144);put(wire+136,0x3f800000);put(wire+140,160);
    put(wire+144,9);put(wire+148,0x1234);put(wire+152,176);put(wire+156,192);
    put(wire+176,1);put(wire+180,100);put(wire+192,2);put(wire+196,1);
    wire[200]=0xff;wire[201]=0xfe;
    CHECK(font64_decode(wire,sizeof wire,2,1,1,arena,sizeof arena,resolve,&calls,&v));
    Font64Sample *s=v.instruments[0]->normal.sample;
    CHECK(s&&v.instruments[1]->normal.sample==s&&v.drums[0]->tuned.sample==s&&v.sfx[0].tuned.sample==s);
    CHECK(calls==1&&v.sample_count==1&&s->flags==(9u<<8|128u|32u));
    CHECK((uintptr_t)s->sampleAddr==(uintptr_t)UINT64_C(0x100001234));
    CHECK(s->loop->start==1&&s->loop->end==100&&s->book->order==2&&s->book->coefficients[0]==-2);
    CHECK(v.instruments[0]->envelope==v.drums[0]->envelope&&v.instruments[0]->envelope!=wire+160);
    CHECK(v.instruments[0]->normal.tuning==1.0f);
    CHECK(!font64_decode(wire,sizeof wire,2,1,1,arena,256,resolve,&calls,&v)&&!v.instruments);
    put(wire+156,252);CHECK(!font64_decode(wire,sizeof wire,2,1,1,arena,sizeof arena,resolve,&calls,&v));
    puts("bounded native soundfont graph, shared samples, native pointers and malformed inputs passed");
    return 0;
}
