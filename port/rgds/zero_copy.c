#define _GNU_SOURCE
#include "zero_copy.h"
#ifdef TARGET_RGDS_ZC
#include "rg64_oot_zc_client.h"
#include "fi_export.h"
#include "zc_menu_logic.h"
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
static uint32_t submitted,guest_end,fi_task,ui_state;
static int fi_disabled,fi_alloc_failed;
extern int port_rgds_fps_mode;
extern void port_options_save(void);
extern void port_ss_quit_request(void);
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
    return
#ifdef TARGET_RGDS_NATIVE_AUDIT
        optional_local_file("oot64.cart")&&
#else
        optional_local_file("oot.cart")&&
#endif
        optional_local_file("options.txt")&&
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
#ifndef TARGET_RGDS_LOCAL
static int share_section(char *start,char *stop,char *page_end,const char *name){
    uintptr_t lo=(uintptr_t)start,end=(uintptr_t)stop,hi=(uintptr_t)page_end;
    if(lo>end||end>hi||(lo&4095u)||(hi&4095u)||lo<RG64_ZC_BASE||hi>RG64_ZC_BASE+RG64_ZC_SPAN)return 0;
    if(hi==lo)return 1;
    if(!rg64_zc_share_static(ram_fd,(uint32_t)lo,(uint32_t)(hi-lo)))return 0;
    fprintf(stderr,"[zc] shared section %s bytes=%u (one startup migration)\n",name,(unsigned)(hi-lo));
    return 1;
}
#endif
int rgds_zc_prepare_statics(void){
    const char *enabled=getenv("RGDS_ZC_SHARE_STATICS");
    if(!enabled||strcmp(enabled,"1"))return 1;
#ifdef TARGET_RGDS_LOCAL
    fprintf(stderr,"[rgds-local] static mirroring/remapping is forbidden in local mode\n");
    return 0;
#else
    /* Called before os_platform_init creates game/VI/audio threads. */
    if(ram_fd<0||!share_section(__start_game_data,__stop_game_data,__rgds_zc_data_page_end,"game_data")||
       !share_section(__start_game_bss,__stop_game_bss,__rgds_zc_bss_page_end,"game_bss")){
        fprintf(stderr,"[zc] isolated static section remap failed; aborting before boot\n");return 0;
    }
    return 1;
#endif
}
int Port_ZcPauseFast(void){
    const char *v=getenv("RGDS_ZC_PAUSE_FAST");
    return !v||strcmp(v,"0");
}
int rgds_zc_start(uint32_t end){
    guest_end=end;
#ifdef TARGET_RGDS_LOCAL
    /* Compile-time profile: no process launch path or worker executable. */
    const char *worker=NULL;
#else
    const char *worker=getenv("RGDS_ZC_WORKER");
#endif
    const char *headless=getenv("RGDS_ZC_HEADLESS");
    if(ram_fd<0
#ifndef TARGET_RGDS_LOCAL
       ||!worker||worker[0]!='/'||access(worker,X_OK)<0
#endif
       ){
#ifdef TARGET_RGDS_LOCAL
        fprintf(stderr,"[rgds-local] guest RAM not mapped\n");
#else
        fprintf(stderr,"[zc] require an absolute executable RGDS_ZC_WORKER and mapped RAM\n");
#endif
        return 0;
    }
    int window=!(headless&&!strcmp(headless,"1"));
    rg64_zc *z=rg64_zc_open(worker,ram_fd,shared_bytes,end,window);
    close(ram_fd);ram_fd=-1;
    if(!z)return 0;
    __atomic_store_n(&bridge,z,__ATOMIC_RELEASE);
    rg64_zc_ui(z,__atomic_load_n(&ui_state,__ATOMIC_ACQUIRE));
#ifdef TARGET_RGDS_LOCAL
    fprintf(stderr,"[rgds-local] ARM64 in-process renderer, guest RAM=%u window=%d; no graphics worker\n",shared_bytes,window);
#else
    fprintf(stderr,"[zc] ARM%u game -> ARM64 GPU, RAM=%u end=%08x window=%d\n",(unsigned)(sizeof(void*)*8),shared_bytes,end,window);
#endif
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
static void publish_ui(uint32_t state){
    uint32_t old=__atomic_exchange_n(&ui_state,state,__ATOMIC_ACQ_REL);
    if(old!=state){
        Port_FiDontInterpolateFrame();
        rg64_zc *z=__atomic_load_n(&bridge,__ATOMIC_ACQUIRE);
        if(z)rg64_zc_ui(z,state);
        if((old&RG64_ZC_UI_OPEN)&&!(state&RG64_ZC_UI_OPEN)){
            port_rgds_fps_mode=(int)(state&RG64_ZC_UI_MODE_MASK);
            port_options_save();
        }
    }
}
int rgds_zc_menu_active(void){return !!(__atomic_load_n(&ui_state,__ATOMIC_ACQUIRE)&RG64_ZC_UI_OPEN);}
void rgds_zc_menu_toggle(void){
    publish_ui(zc_menu_toggle(__atomic_load_n(&ui_state,__ATOMIC_ACQUIRE)));
    miyoo_rumble_off();
}
void rgds_zc_menu_close(void){
    publish_ui(__atomic_load_n(&ui_state,__ATOMIC_ACQUIRE)&RG64_ZC_UI_MODE_MASK);
}
void rgds_zc_menu_key(int key){
    uint32_t old=__atomic_load_n(&ui_state,__ATOMIC_ACQUIRE);
    int quit=0;uint32_t state=zc_menu_key(old,key,&quit);
    if(fi_disabled)state&=~RG64_ZC_UI_MODE_MASK;
    publish_ui(state);
    if(quit)port_ss_quit_request();
}
int rgds_zc_fi_enabled(void){
    const char *disable=getenv("RG64_ZC_DISABLE_FI");
    fi_disabled=disable&&!strcmp(disable,"1");
#ifdef TARGET_RGDS_LOCAL
    /* No MAP_FIXED scratch remap inside the game. */
    fi_disabled=1;
#endif
    if(fi_disabled)port_rgds_fps_mode=0;
    if(port_rgds_fps_mode<0||port_rgds_fps_mode>2)port_rgds_fps_mode=0;
    __atomic_store_n(&ui_state,(uint32_t)port_rgds_fps_mode,__ATOMIC_RELEASE);
    const char *v=getenv("RGDS_ZC_FI_TASK"),*dir=getenv("RGDS_ZC_FI_DIR");
    if(v&&dir&&*dir
#ifdef TARGET_RGDS_LOCAL
       &&!fi_disabled
#endif
       ){
        char *end;errno=0;long task=strtol(v,&end,10);
        if(!errno&&end!=v&&!*end&&task>=1&&task<=INT_MAX)fi_task=(uint32_t)task;
    }
    if(fi_task)fprintf(stderr,"[zc-fi] opt-in diagnostic task=%u\n",fi_task);
#ifdef TARGET_RGDS_LOCAL
    return 0; /* no extra frames in the direct canonical profile */
#else
    return 1; /* permit recording to be enabled by the menu later */
#endif
}
int rgds_zc_want_fi(void){
    uint32_t state=__atomic_load_n(&ui_state,__ATOMIC_ACQUIRE);
    return (fi_task&&__atomic_load_n(&submitted,__ATOMIC_ACQUIRE)<fi_task)||
           (!fi_disabled&&!__atomic_load_n(&fi_alloc_failed,__ATOMIC_ACQUIRE)&&
            !(state&RG64_ZC_UI_OPEN)&&(state&RG64_ZC_UI_MODE_MASK));
}
#ifndef TARGET_RGDS_LOCAL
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
/* Generate genuine donor replacement records for the exact current task.
 * The worker keeps game state canonical, even on 30-mode B ticks. */
static int submit_with_fi(rg64_zc *z,uint32_t dl,rg64_zc_reply *reply){
    static FiRepl *repl;static rg64_fi_packet *p[2];
    static unsigned phase,last_mode;
    uint32_t state=__atomic_load_n(&ui_state,__ATOMIC_ACQUIRE);
    unsigned mode=state&RG64_ZC_UI_MODE_MASK;
    if(mode!=last_mode){phase=0;last_mode=mode;}
    if(fi_task&&__atomic_load_n(&submitted,__ATOMIC_ACQUIRE)+1==fi_task){
        export_fi(dl);phase=0;return rg64_zc_task(z,dl,reply);
    }
    int cs,ps;
    if(!mode||fi_disabled||(state&RG64_ZC_UI_OPEN)||
       __atomic_load_n(&fi_alloc_failed,__ATOMIC_ACQUIRE)||
       !port_fi_pair((const void*)(uintptr_t)dl,&cs,&ps)||cs==ps){
        phase=0;return rg64_zc_task(z,dl,reply);
    }
    if(!repl)repl=calloc(1,sizeof *repl);
    for(unsigned i=0;i<2;i++)if(!p[i])p[i]=malloc(sizeof *p[i]);
    if(!repl||!p[0]||!p[1]){
        __atomic_store_n(&fi_alloc_failed,1,__ATOMIC_RELEASE);
        fprintf(stderr,"[zc-fi] replacement memory unavailable; canonical only\n");
        return rg64_zc_task(z,dl,reply);
    }
    unsigned mask=mode==2?3u:(phase?2u:1u);
    for(unsigned i=0;i<2;i++)if(mask&(1u<<i)){
        port_fi_build(cs,ps,(float)(i+1)/3.0f,repl);
        if(!rgds_fi_pack(repl,dl,guest_end,i+1,p[i])||
           !(p[i]->matrices||p[i]->skins||p[i]->tiles||p[i]->commands)){
            phase=0;return rg64_zc_task(z,dl,reply);
        }
    }
    if(mode==1)phase^=1u;
    return rg64_zc_task_fi(z,dl,mode,mask&1?p[0]:NULL,mask&2?p[1]:NULL,reply);
}
#else
static int submit_with_fi(rg64_zc *z,uint32_t dl,rg64_zc_reply *reply){
    return rg64_zc_task(z,dl,reply);
}
#endif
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
    rg64_zc_reply r;
    if(!submit_with_fi(z,dl,&r)){fatal_bridge("graphics task");return 0;}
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
