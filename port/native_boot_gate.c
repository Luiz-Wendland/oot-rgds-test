/* A local native cart must match the exact link and isolated session. */
#ifdef TARGET_RGDS_NATIVE_AUDIT
#define _GNU_SOURCE
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/stat.h>
extern const unsigned int port_native_cart_id;
static uint32_t le32(const unsigned char *p){
    return (uint32_t)p[0]|((uint32_t)p[1]<<8)|((uint32_t)p[2]<<16)|((uint32_t)p[3]<<24);
}
int Port_NativeCartValid(const char *path,uint32_t expected){
    static const unsigned char magic[16]="OOT64-CART-v1";
    unsigned char buf[65536],tail[32];
    uint32_t lut[256],crc=0xffffffffu;
    struct stat st;
    if(!expected)return 0;
    int fd=open(path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC);
    if(fd<0)return 0;
    if(fstat(fd,&st)||!S_ISREG(st.st_mode)||st.st_nlink!=1||st.st_size<96||st.st_size>0x0fc00000){
        close(fd);return 0;
    }
    FILE *fp=fdopen(fd,"rb");
    if(!fp){close(fd);return 0;}
    int ok=0;
    if(fseek(fp,-32,SEEK_END)||fread(tail,1,32,fp)!=32||
       memcmp(tail,magic,16)||le32(tail+16)!=1||le32(tail+20)!=(uint32_t)st.st_size||
       le32(tail+24)!=expected||le32(tail+28)||fseek(fp,0,SEEK_SET))goto done;
    for(unsigned i=0;i<256;i++){
        uint32_t x=i;
        for(int k=0;k<8;k++)x=(x>>1)^((x&1)?0xedb88320u:0);
        lut[i]=x;
    }
    size_t left=(size_t)st.st_size-32;
    while(left){
        size_t n=left<sizeof buf?left:sizeof buf;
        if(fread(buf,1,n,fp)!=n)goto done;
        for(size_t i=0;i<n;i++)crc=lut[(crc^buf[i])&255]^(crc>>8);
        left-=n;
    }
    ok=(crc^0xffffffffu)==expected;
done:
    fclose(fp);return ok;
}
int Port_NativeBootAllowed(int argc,char **argv){
    char cwd[4096];
    const char *name;
    if(!port_native_cart_id||argc<2||strcmp(argv[1],"--native-first-boot")||
       !getcwd(cwd,sizeof cwd))goto reject;
    name=strrchr(cwd,'/');name=name?name+1:cwd;
    if(strncmp(name,"ZeldaOoT-ZC-ARM64-",sizeof("ZeldaOoT-ZC-ARM64-")-1)||
       strlen(name)<=sizeof("ZeldaOoT-ZC-ARM64-")-1)goto reject;
    for(int i=2;i<argc;i++){
        if(!strcmp(argv[i],"--rom")||!strcmp(argv[i],"--cart")||
           !strcmp(argv[i],"--swapmap")||!strcmp(argv[i],"--sram"))goto reject;
    }
    if(!Port_NativeCartValid("oot64.cart",port_native_cart_id))goto reject;
    fprintf(stderr,"[arm64] matching private native cartridge verified; experimental first boot\n");
    return 1;
reject:
    fprintf(stderr,"[arm64] link probe or mismatched native cartridge/session; no boot\n");
    return 0;
}
#endif
