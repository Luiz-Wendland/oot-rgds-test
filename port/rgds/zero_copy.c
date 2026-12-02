#define _GNU_SOURCE
#include "zero_copy.h"
#ifdef TARGET_RGDS_ZC
#include "rg64_oot_zc_client.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static int ram_fd=-1,stopping;
static uint32_t shared_bytes;
static rg64_zc *bridge;
static uint32_t submitted;
static int optional_local_file(const char *path){
    struct stat st;
    if(lstat(path,&st)<0)return errno==ENOENT;
    return S_ISREG(st.st_mode)&&st.st_nlink==1;
}
int rgds_zc_session_ok(void){
    char cwd[4096],marker[64]={0};
    struct stat st;
    if(!getcwd(cwd,sizeof cwd))return 0;
    const char *name=strrchr(cwd,'/');name=name?name+1:cwd;
    if(strncmp(name,"ZeldaOoT-ZC-",12)||strlen(name)<=12)return 0;
    if(lstat(".rgds64-zc-session",&st)<0||!S_ISREG(st.st_mode)||st.st_nlink!=1)return 0;
    FILE *f=fopen(".rgds64-zc-session","r");
    if(!f)return 0;
    int ok=fgets(marker,sizeof marker,f)!=NULL&&!strcmp(marker,"RGDS64-ZC-EXPERIMENT-1\n");
    fclose(f);
    if(!ok)return 0;
    if(lstat("saves-zc",&st)<0){if(errno!=ENOENT||mkdir("saves-zc",0700)<0)return 0;}
    else if(!S_ISDIR(st.st_mode))return 0;
    return optional_local_file("oot.cart")&&optional_local_file("options.txt")&&
        optional_local_file("saves-zc/oot.sav")&&optional_local_file("saves-zc/oot_test.sav");
}
int rgds_zc_map_ram(uint32_t bytes){
    if(ram_fd>=0)return -1;
    ram_fd=rg64_zc_map_ram(bytes);
    if(ram_fd<0){perror("RGDS64 shared N64 RAM");return -1;}
    shared_bytes=bytes;return 0;
}
int rgds_zc_start(uint32_t end){
    const char *worker=getenv("RGDS_ZC_WORKER");
    const char *headless=getenv("RGDS_ZC_HEADLESS");
    if(ram_fd<0||!worker||worker[0]!='/'||access(worker,X_OK)<0){
        fprintf(stderr,"[zc] require an absolute executable RGDS_ZC_WORKER and mapped RAM\n");return 0;
    }
    int window=!(headless&&!strcmp(headless,"1"));
    rg64_zc *z=rg64_zc_open(worker,ram_fd,shared_bytes,end,window);
    close(ram_fd);ram_fd=-1;
    if(!z)return 0;
    __atomic_store_n(&bridge,z,__ATOMIC_RELEASE);
    fprintf(stderr,"[zc] real ARM32 game -> ARM64 GPU, RAM=%u end=%08x window=%d\n",shared_bytes,end,window);
    return 1;
}
static void fatal_bridge(const char *stage){
    if(__atomic_load_n(&stopping,__ATOMIC_ACQUIRE))return;
    fprintf(stderr,"[zc] fatal GPU bridge failure: %s, tasks=%u; no software fallback\n",stage,submitted);
    fflush(stderr);
    /* The launcher owns the process group. Closing the parent socket also
       lets the helper detect EOF. Do not emit a fake SP/DP completion. */
    _exit(70);
}
int rgds_zc_submit(uint32_t dl,uint32_t *commands){
    if(!commands)return 0;
    *commands=0;
    if(__atomic_load_n(&stopping,__ATOMIC_ACQUIRE))return 1;
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    rg64_zc_reply r;
    if(!z||!rg64_zc_task(z,dl,&r)){fatal_bridge("graphics task");return 0;}
    *commands=r.commands;submitted++;
    if(submitted==1||submitted%120==0){
        uint64_t static_copied=0;
        if(!rg64_zc_stats(z,&r,&static_copied)){fatal_bridge("statistics");return 0;}
        fprintf(stderr,"[zc] tasks=%u presents=%u draws=%u readbacks=%u depth_queries=%u color_syncs=%u shared_ram_copy=0 static_copied=%llu\n",
            r.tasks,r.presents,r.draws,r.readbacks,r.depth_queries,r.color_syncs,(unsigned long long)static_copied);
    }
    return 1;
}
void rgds_zc_vi(const void *fb,int blank){
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    if(z&&!__atomic_load_n(&stopping,__ATOMIC_ACQUIRE))
        rg64_zc_vi(z,blank?0:(uint32_t)(uintptr_t)fb);
}
void rgds_zc_shutdown(void){
    if(__atomic_exchange_n(&stopping,1,__ATOMIC_ACQ_REL))return;
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    if(z)rg64_zc_stop(z);
    /* Other game threads can still be unwinding or publishing VI. Keep the
       parent mapping/object valid until process exit; worker is reaped. */
    if(ram_fd>=0){close(ram_fd);ram_fd=-1;}
}
unsigned short rgds_zc_zread(const void *zram,int x,int y){
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    uint32_t word;
    if(!z||!rg64_zc_depth(z,(uint32_t)(uintptr_t)zram,x,y,&word)){
        fatal_bridge("CPU depth sample");return 0;
    }
    /* Existing game patches byte-swap gx_hr_zread's native u16 result. */
    return __builtin_bswap16((uint16_t)word);
}
void Port_ZcColorRead(const void *address,unsigned bytes){
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    if(address&&bytes&&(!z||!rg64_zc_sync_color(z,(uint32_t)(uintptr_t)address,bytes)))
        fatal_bridge("CPU color synchronization");
}
void Port_ZcColorWritten(const void *address,unsigned bytes){
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    if(address&&bytes&&(!z||!rg64_zc_invalidate(z,(uint32_t)(uintptr_t)address,bytes)))
        fatal_bridge("CPU color invalidation");
}
#endif
