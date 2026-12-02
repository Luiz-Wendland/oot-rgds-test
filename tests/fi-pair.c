#define _GNU_SOURCE
#include "rgds/fi_export.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
int port_rgds_fps_mode=2,miyoo_opt_perf=0;
int rgds_zc_want_fi(void){return 1;}
float Math_SinS(int16_t a){return sinf((float)a*3.14159265358979323846f/32768.0f);}
float Math_CosS(int16_t a){return cosf((float)a*3.14159265358979323846f/32768.0f);}
#define CHECK(x) do{if(!(x)){fprintf(stderr,"FI pair:%d %s\n",__LINE__,#x);return 1;}}while(0)
int main(void){
    uint32_t b=RG64_FI_BASE,e=b+65536;void *ram=mmap((void*)(uintptr_t)b,65536,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0);
    CHECK(ram==(void*)(uintptr_t)b);port_fi_enabled=1;
    uint32_t *scroll=(void*)(uintptr_t)(b+0x300),*cmd=(void*)(uintptr_t)(b+0x400);
    unsigned char *skin=(void*)(uintptr_t)(b+0x500);
    const void *key=(void*)(uintptr_t)(b+0x600),*tag=ram;
    float m[16]={1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1};
    for(unsigned i=0;i<2;i++){
        Port_FiStartRecord();Port_FiOpenChild(key,3);m[12]=6*i;
        Port_FiMtxF(m,(void*)(uintptr_t)(b+0x200));
        uint32_t uls=12u+2u*i;
        scroll[0]=0xf2000000u|(uls<<12);scroll[1]=((32u+uls)<<12)|32u;
        Port_FiTexScroll(scroll);cmd[0]=0xfa000000;cmd[1]=i?0xffffffffu:0x30303030u;Port_FiCmd(cmd,0);
        int16_t xyz[3]={(int16_t)(9*i),2,3};memcpy(skin,xyz,6);skin[12]=127;
        Port_FiSkinVtx(key,skin,1);Port_FiCloseChild();Port_FiStopRecord(tag);
    }
    int cs,ps;CHECK(port_fi_pair(tag,&cs,&ps)&&cs!=ps);
    FiRepl *one=calloc(1,sizeof *one),*two=calloc(1,sizeof *two),*serial=calloc(1,sizeof *serial);
    rg64_fi_packet *a=malloc(sizeof *a),*z=malloc(sizeof *z);CHECK(one&&two&&serial&&a&&z);
    port_fi_build_pair(cs,ps,one,two);
    for(unsigned i=1;i<=2;i++){
        port_fi_build(cs,ps,(float)i/3.0f,serial);
        CHECK(rgds_fi_pack(i==1?one:two,b,e,i,a)&&rgds_fi_pack(serial,b,e,i,z));
        CHECK(a->matrices==1&&a->skins==1&&a->tiles==1&&a->commands==1);
        CHECK(!memcmp(a,z,sizeof *a));
    }
    free(one);free(two);free(serial);free(a);free(z);munmap(ram,65536);
    puts("Paired traversal equals separate poses byte-for-byte, including matrix, skin, scroll and commands");return 0;
}
