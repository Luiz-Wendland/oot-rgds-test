#define _GNU_SOURCE
#include "zero_copy.h"
#ifdef TARGET_RGDS_ZC
#include "rg64_oot_zc_client.h"
#include "fi_export.h"
#include <fcntl.h>
#include <limits.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static int ram_fd=-1,stopping;
static uint32_t shared_bytes;
static rg64_zc *bridge;
static uint32_t submitted,guest_end,fi_task;
static void *jpeg_scratch;
static uint32_t jpeg_decodes;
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
/* Linker-defined regions contain only game_data/game_bss and their own
 * alignment padding. Never remap regular ELF .text/.data/.bss or libc. */
extern char __start_game_data[],__stop_game_data[],__rgds_zc_data_page_end[];
extern char __start_game_bss[],__stop_game_bss[],__rgds_zc_bss_page_end[];
static int share_section(char *start,char *stop,char *page_end,const char *name){
    uintptr_t lo=(uintptr_t)start,end=(uintptr_t)stop,hi=(uintptr_t)page_end;
    if(lo>end||end>hi||(lo&4095u)||(hi&4095u)||lo<RG64_ZC_BASE||hi>RG64_ZC_BASE+RG64_ZC_SPAN)return 0;
    if(hi==lo)return 1;
    if(!rg64_zc_share_static(ram_fd,(uint32_t)lo,(uint32_t)(hi-lo)))return 0;
    fprintf(stderr,"[zc] shared section %s bytes=%u (one startup migration)\n",name,(unsigned)(hi-lo));
    return 1;
}
int rgds_zc_prepare_statics(void){
    const char *enabled=getenv("RGDS_ZC_SHARE_STATICS");
    if(!enabled||strcmp(enabled,"1"))return 1;
    /* Called before os_platform_init creates game/VI/audio threads. */
    if(ram_fd<0||!share_section(__start_game_data,__stop_game_data,__rgds_zc_data_page_end,"game_data")||
       !share_section(__start_game_bss,__stop_game_bss,__rgds_zc_bss_page_end,"game_bss")){
        fprintf(stderr,"[zc] isolated static section remap failed; aborting before boot\n");return 0;
    }
    return 1;
}
int Port_ZcPauseFast(void){
    const char *v=getenv("RGDS_ZC_PAUSE_FAST");
    return !v||strcmp(v,"0");
}
int rgds_zc_start(uint32_t end){
    guest_end=end;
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
    fprintf(stderr,"[zc] fatal GPU bridge failure: %s, tasks=%u; no software fallback\n",stage,__atomic_load_n(&submitted,__ATOMIC_ACQUIRE));
    fflush(stderr);
    /* The launcher owns the process group. Closing the parent socket also
       lets the helper detect EOF. Do not emit a fake SP/DP completion. */
    _exit(70);
}
void rgds_zc_ownership_failure(const char *stage){
    /* Unlike a shutdown notification, an ownership barrier failure must
       never permit the game to continue writing shared graphics memory. */
    fprintf(stderr,"[zc] unsafe graphics ownership boundary: %s\n",stage);
    fflush(stderr);_exit(70);
}
void *Port_ZcJpegScratch(void){
    /* Jpeg_Decode only passes this pointer to the CPU Jpeg_CopyToZbuffer
       pixel loop. It is not an RSP address or a display-list resource.
       Allocate outside game sections rather than alias the GPU's depth. */
    if(!jpeg_scratch)jpeg_scratch=malloc(320u*240u*2u);
    if(!jpeg_scratch)rgds_zc_ownership_failure("JPEG scratch allocation");
    memset(jpeg_scratch,0,320u*240u*2u);
    fprintf(stderr,"[zc-jpeg] decode=%u private_scratch_bytes=153600 tasks=%u\n",
        ++jpeg_decodes,__atomic_load_n(&submitted,__ATOMIC_ACQUIRE));
    return jpeg_scratch;
}
void Port_ZcTraceScene(int scene,int room,int pause,unsigned frame){
    static int last_scene=-32768,last_room=-32768,last_pause=-32768;
    if(scene==last_scene&&room==last_room&&pause==last_pause)return;
    last_scene=scene;last_room=room;last_pause=pause;
    struct timespec ts={0};
    clock_gettime(CLOCK_MONOTONIC,&ts);
    uint64_t ns=(uint64_t)ts.tv_sec*1000000000ull+(uint64_t)ts.tv_nsec;
    fprintf(stderr,"[zc-scene] ns=%llu scene=%d room=%d pause=%d game_frame=%u tasks=%u\n",
        (unsigned long long)ns,scene,room,pause,frame,__atomic_load_n(&submitted,__ATOMIC_ACQUIRE));
}
int rgds_zc_fi_enabled(void){
    const char *v=getenv("RGDS_ZC_FI_TASK"),*dir=getenv("RGDS_ZC_FI_DIR");
    if(!v||!dir||!*dir)return 0;
    char *end;errno=0;long task=strtol(v,&end,10);
    if(errno||end==v||*end||task<1||task>INT_MAX)return 0;
    fi_task=(uint32_t)task;
    fprintf(stderr,"[zc-fi] opt-in recorder task=%u; gameplay remains 20 Hz\n",fi_task);
    return 1;
}
static int write_fi(int fd,const char *name,const rg64_fi_packet *p){
    int f=openat(fd,name,O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW|O_CLOEXEC,0600);
    if(f<0)return 0;
    FILE *out=fdopen(f,"wb");
    if(!out){close(f);unlinkat(fd,name,0);return 0;}
    int ok=fwrite(p,1,sizeof *p,out)==sizeof *p;
    if(fclose(out)!=0)ok=0;
    if(!ok)unlinkat(fd,name,0);
    return ok;
}
static void export_fi(uint32_t dl){
    if(!fi_task||__atomic_load_n(&submitted,__ATOMIC_ACQUIRE)+1!=fi_task)return;
    const char *dir=getenv("RGDS_ZC_FI_DIR");
    int fd=dir?open(dir,O_RDONLY|O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC):-1;
    struct stat st;
    int cs,ps,first=0,ok=0;
    FiRepl *r=NULL;rg64_fi_packet *p=NULL;
    if(fd>=0&&fstat(fd,&st)==0&&st.st_uid==geteuid()&&!(st.st_mode&077)&&
       port_fi_pair((const void*)(uintptr_t)dl,&cs,&ps)&&cs!=ps){
        r=calloc(1,sizeof *r);p=malloc(sizeof *p);
        if(r&&p){
            port_fi_build(cs,ps,1.0f/3.0f,r);
            first=rgds_fi_pack(r,dl,guest_end,1,p)&&write_fi(fd,"step1.fi",p);
            if(first){
                port_fi_build(cs,ps,2.0f/3.0f,r);
                ok=rgds_fi_pack(r,dl,guest_end,2,p)&&write_fi(fd,"step2.fi",p);
                if(!ok)unlinkat(fd,"step1.fi",0);
            }
        }
    }
    free(r);free(p);if(fd>=0)close(fd);
    fprintf(stderr,"[zc-fi] task=%u sidecars=%s (no live interpolation)\n",fi_task,ok?"ok":"skipped");
}
static int guest_address(const void *p,uint32_t bytes,uint32_t *out){
    uintptr_t a=(uintptr_t)p;
    if(!bytes||a<RG64_ZC_BASE||a>=guest_end||bytes>guest_end-a)return 0;
    *out=(uint32_t)a;return 1;
}
int rgds_zc_submit(const void *dl_ptr,uint32_t *commands){
    if(!commands)return 0;
    *commands=0;
    if(__atomic_load_n(&stopping,__ATOMIC_ACQUIRE))return 1;
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    uint32_t dl;
    if(!guest_address(dl_ptr,8,&dl)||!z){fatal_bridge("graphics address");return 0;}
    export_fi(dl);
    rg64_zc_reply r;
    if(!rg64_zc_task(z,dl,&r)){fatal_bridge("graphics task");return 0;}
    *commands=r.commands;
    uint32_t count=__atomic_add_fetch(&submitted,1,__ATOMIC_RELEASE);
    if(count==1||count%120==0){
        uint64_t static_copied=0;
        if(!rg64_zc_stats(z,&r,&static_copied)){fatal_bridge("statistics");return 0;}
        fprintf(stderr,"[zc] tasks=%u presents=%u draws=%u readbacks=%u depth_queries=%u color_syncs=%u shared_ram_copy=0 static_copied=%llu\n",
            r.tasks,r.presents,r.draws,r.readbacks,r.depth_queries,r.color_syncs,(unsigned long long)static_copied);
    }
    return 1;
}
void rgds_zc_vi(const void *fb,int blank){
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    if(z&&!__atomic_load_n(&stopping,__ATOMIC_ACQUIRE)){
        uint32_t addr=0;
        if(!blank&&fb&&!guest_address(fb,1,&addr)){fatal_bridge("VI address");return;}
        rg64_zc_vi(z,addr);
    }
}
void rgds_zc_shutdown(void){
    if(__atomic_exchange_n(&stopping,1,__ATOMIC_ACQ_REL))return;
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    if(z)rg64_zc_stop(z);
    /* Other game threads can still be unwinding or publishing VI. Keep the
       parent mapping/object valid until process exit; worker is reaped. */
    if(ram_fd>=0){close(ram_fd);ram_fd=-1;}
}
void Port_ZcDepthWords(const void *zram,const int xy[][2],unsigned count,unsigned short *out){
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    uint32_t words[RG64_ZC_DEPTH_MAX],addr;
    if(!out||!count||count>RG64_ZC_DEPTH_MAX||!z||!guest_address(zram,1,&addr)||
       !rg64_zc_depth_many(z,addr,xy,count,words)){
        rgds_zc_ownership_failure("CPU depth batch");
    }
    /* Return native-endian compressed N64 words, not swapped u16s. */
    for(unsigned i=0;i<count;i++)out[i]=(uint16_t)words[i];
}
int Port_ZcDepthBatchEnabled(void){
    const char *v=getenv("RGDS_ZC_DEPTH_BATCH");
    return !v||strcmp(v,"0");
}
unsigned short rgds_zc_zread(const void *zram,int x,int y){
    /* The N64 sun sample may lie just outside the viewport. Treat it
       as occluded, never read out of bounds or crash the bridge. */
    if(x<0||x>=320||y<0||y>=240)return 0;
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    uint32_t word,addr;
    if(!z||!guest_address(zram,1,&addr)||!rg64_zc_depth(z,addr,x,y,&word)){
        fatal_bridge("CPU depth sample");return 0;
    }
    /* Existing game patches byte-swap gx_hr_zread's native u16 result. */
    return __builtin_bswap16((uint16_t)word);
}
void Port_ZcColorRead(const void *address,unsigned bytes){
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    uint32_t addr;
    if(address&&bytes&&(!z||!guest_address(address,bytes,&addr)||!rg64_zc_sync_color(z,addr,bytes)))
        fatal_bridge("CPU color synchronization");
}
void Port_ZcColorWritten(const void *address,unsigned bytes){
    rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
    uint32_t addr;
    if(address&&bytes&&(!z||!guest_address(address,bytes,&addr)||!rg64_zc_invalidate(z,addr,bytes)))
        fatal_bridge("CPU color invalidation");
}
#endif
