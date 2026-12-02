#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
const unsigned int port_native_cart_id=0;
extern int Port_NativeCartValid(const char*,uint32_t);
extern int Port_NativeBootAllowed(int,char**);
int main(int argc,char **argv){
    if(argc!=3)return 2;
    uint32_t id=(uint32_t)strtoul(argv[2],0,16);
    if(!Port_NativeCartValid(argv[1],id)||Port_NativeCartValid(argv[1],id^1)||
       Port_NativeCartValid(argv[1],0)||Port_NativeBootAllowed(argc,argv))return 1;
    FILE *f=fopen(argv[1],"r+b");
    if(!f||fputc(0xaa,f)==EOF||fclose(f))return 1;
    if(Port_NativeCartValid(argv[1],id))return 1;
    puts("Native cartridge identity, probe guard and corruption rejection passed");
    return 0;
}
