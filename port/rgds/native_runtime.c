/* Native ARM64 game adapter. The game-facing Port_Zc/rgds_zc hook
 * names remain stable for the pinned decomp patches; the implementation
 * does not include the v4 protocol or link a compatibility client. */
#define _GNU_SOURCE
#include "zero_copy.h"
#ifdef TARGET_RGDS_LOCAL
#include "rg64_oot_local.h"
#include "rg64_oot_guest.h"
#include "rgds_memory.h"
#include "rgds_menu.h"
#include "fi_export.h"
#include "../miyoo/miyoo.h"
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

static rg64_oot_local *renderer;
static uint32_t guest_bytes,submitted,menu_view;
static int stopping,quit_sent;
static uint32_t guest_end;
static int fi_allowed,fi_alloc_failed;
static uint64_t fi_off,fi_disabled,fi_no_pair,fi_cut,fi_bad_export,fi_sent;
static uint64_t fi_build_ns,fi_pack_ns,fi_call_ns,fi_build_count,fi_pack_count,fi_pair_builds;
static uint64_t fi_clock(void){struct timespec t;if(clock_gettime(CLOCK_MONOTONIC,&t))return 0;return (uint64_t)t.tv_sec*1000000000ull+t.tv_nsec;}
static RgdsMenu menu;
static void *jpeg_scratch;
static uint32_t jpeg_decodes;
extern int port_rgds_fps_mode;
extern void port_options_save(void);
extern void port_ss_quit_request(void);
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
        optional_local_file("options.txt")&&optional_local_file("native-menu.cfg")&&
        optional_local_file("saves-zc/oot.sav")&&optional_local_file("saves-zc/oot_test.sav");
}

static rg64_oot_local *current(void){return __atomic_load_n(&renderer,__ATOMIC_ACQUIRE);}
static int stopping_now(void){return __atomic_load_n(&stopping,__ATOMIC_ACQUIRE);}
int rgds_zc_map_ram(uint32_t bytes){
    if(guest_bytes||!bytes||bytes>RG64_OOT_GUEST_SPAN)return -1;
    if(!rgds_memory_map(RG64_OOT_GUEST_BASE,bytes)){perror("native guest RAM");return -1;}
    guest_bytes=bytes;
    return 0;
}
int rgds_zc_prepare_statics(void){
    const char *old=getenv("RGDS_ZC_SHARE_STATICS");
    if(old&&!strcmp(old,"1")){
        fprintf(stderr,"[rgds-native] static remapping is forbidden\n");return 0;
    }
    return guest_bytes!=0;
}
static int number(const char *name,int fallback,int low,int high){
    const char *v=getenv(name);
    if(!v||!*v)return fallback;
    char *end;errno=0;long n=strtol(v,&end,10);
    return !errno&&end!=v&&!*end&&n>=low&&n<=high?(int)n:-1;
}
static int setting(const char *name,int fallback){
    const char *v=getenv(name);
    return v?strcmp(v,"0")!=0:fallback;
}
int Port_ZcPauseFast(void){return setting("RGDS_NATIVE_PAUSE_FAST",1);}
int Port_ZcDepthBatchEnabled(void){return setting("RGDS_NATIVE_DEPTH_BATCH",1);}
int Port_ZcDepthCallbackBatchEnabled(void){
    return Port_ZcDepthBatchEnabled()&&setting("RGDS_NATIVE_DEPTH_CALLBACK_BATCH",0);
}
static void fatal_graphics(const char *stage){
    if(stopping_now())return;
    fprintf(stderr,"[rgds-native] graphics failure: %s tasks=%u\n",stage,__atomic_load_n(&submitted,__ATOMIC_ACQUIRE));
    fflush(stderr);_exit(70);
}
void rgds_zc_ownership_failure(const char *stage){
    fprintf(stderr,"[rgds-native] unsafe graphics ownership boundary: %s\n",stage);
    fflush(stderr);_exit(70);
}
static void publish_menu(void){
    unsigned mode=menu.fps==60?2u:menu.fps==30?1u:0u;
    uint32_t next=(unsigned)menu.page|(menu.selected<<2)|((unsigned)menu.hud<<5)|(mode<<6);
    uint32_t old=__atomic_exchange_n(&menu_view,next,__ATOMIC_ACQ_REL);
    if((old^next)&(3u|(3u<<6)))Port_FiDontInterpolateFrame();
    port_rgds_fps_mode=(int)mode;
    rg64_oot_local *s=current();
    if(s&&old!=next&&!stopping_now()&&!rg64_oot_local_menu_fps(s,menu.page,menu.selected,menu.hud,menu.fps))
        fatal_graphics("menu");
}
int rgds_zc_fi_enabled(void){
    const unsigned modes[]={20,30,60};
    const char *v=getenv("RGDS_NATIVE_FI");
    fi_allowed=v&&!strcmp(v,"1");
    unsigned default_fps=fi_allowed?(port_rgds_fps_mode==2?60:port_rgds_fps_mode==1?30:20):20;
    int override=fi_allowed?number("RGDS_NATIVE_FPS",0,0,60):0;
    if(override!=20&&override!=30&&override!=60)override=0;
    const char *path=optional_local_file("native-menu.cfg")?"native-menu.cfg":NULL;
    if(!rgds_menu_init_modes(&menu,path,modes,fi_allowed?3:1,default_fps,(unsigned)override))return 0;
    int hud=number("RGDS_NATIVE_HUD",-1,0,1); /* auto/absent preserves saved value */
    if(hud>=0)menu.hud=hud!=0;
    publish_menu();
    fprintf(stderr,"[rgds-native-fi] enabled=%d target=%u; game clock unchanged\n",fi_allowed,menu.fps);
    return fi_allowed;
}
int rgds_zc_want_fi(void){
    uint32_t state=__atomic_load_n(&menu_view,__ATOMIC_ACQUIRE);
    return fi_allowed&&!__atomic_load_n(&fi_alloc_failed,__ATOMIC_ACQUIRE)&&
           !(state&3u)&&((state>>6)&3u);
}
int rgds_zc_start(uint32_t end){
    if(!guest_bytes||end<RG64_OOT_GUEST_BASE+guest_bytes||end>RG64_OOT_GUEST_BASE+RG64_OOT_GUEST_SPAN||current())return 0;
    const char *opt=getenv("RGDS_NATIVE_OPT_PROFILE");
    fprintf(stderr,"[rgds-preflight] opt_profile=%s depth_tile=%d depth_region=%d texture_index=%d texture_reuse=%d texture_batch=%d shader_canonical=%d batch_canonical=%d texture_mask=%d decal_region=%d fi_pair=%d fi_pack_live=%d fi_phase_lock=%d material_runs=%d vertex_memo=%d fi_direct_slot=%d command_blocks=%d projected_memo=%d vertex_resident=%d\n",
        opt?opt:"direct",setting("RG64_OOT_DEPTH_TILE_CACHE",0),
        setting("RG64_OOT_DEPTH_REGION_CACHE",0),setting("RG64_OOT_TEXTURE_INDEX",1),
        setting("RG64_OOT_TEXTURE_REUSE",0),setting("RG64_TEXTURE_BATCH_SAFE",0),
        setting("RG64_SHADER_CANONICAL",0),setting("RG64_BATCH_CANONICAL",0),
        setting("RG64_OOT_TEXTURE_MASK",0),setting("RG64_DECAL_REGION",0),
        setting("RGDS_NATIVE_FI_PAIR",1),setting("RGDS_NATIVE_FI_PACK_LIVE",1),
        setting("RGDS_NATIVE_FI_PHASE_LOCK",1),setting("RG64_OOT_MATERIAL_RUNS",0),
        setting("RG64_OOT_VERTEX_MEMO",0),setting("RGDS_NATIVE_FI_DIRECT_SLOT",0),
        setting("RG64_OOT_COMMAND_BLOCKS",0),setting("RG64_OOT_PROJECTED_MEMO",0),
        setting("RG64_VERTEX_RESIDENT",0));
    int window=!setting("RGDS_NATIVE_HEADLESS",0);
    const char *panel=getenv("RGDS_MENU_PANEL");
    int stacked=!window&&setting("RGDS_NATIVE_DOBRA",0)&&panel&&!strcmp(panel,"bottom");
    /* ROM-free offscreen exercise of the exact stacked compositor.
     * This does not change the window/firmware configuration. */
    int w=window?number("RGDS_NATIVE_WIDTH",640,1,8192):320;
    int h=window?number("RGDS_NATIVE_HEIGHT",480,1,8192):stacked?480:240;
    int tw=window?number("RGDS_NATIVE_TOP_WIDTH",0,0,8192):stacked?320:0;
    int th=window?number("RGDS_NATIVE_TOP_HEIGHT",0,0,8192):stacked?240:0;
    int swap=window?number("RGDS_NATIVE_SWAP_INTERVAL",0,0,1):0;
    if(w<1||h<1||tw<0||th<0||swap<0)return 0;
    rg64_oot_local_config cfg={.abi=RG64_OOT_LOCAL_ABI,.guest_end=end,
        .window=window,.width=w,.height=h,.top_width=tw,.top_height=th,
        .swap_interval=swap,.menu_bottom=panel&&!strcmp(panel,"bottom")};
    char error[512]={0};
    rg64_oot_local *s=rg64_oot_local_start(&cfg,error,sizeof error);
    if(!s){fprintf(stderr,"[rgds-native] start: %s\n",error);return 0;}
    if(!rg64_oot_local_menu_fps(s,menu.page,menu.selected,menu.hud,menu.fps)){
        rg64_oot_local_destroy(s);return 0;
    }
    guest_end=end;
    __atomic_store_n(&renderer,s,__ATOMIC_RELEASE);
    fprintf(stderr,"[rgds-native] direct ARM64 API; private guest RAM=%u window=%d; no IPC client\n",guest_bytes,window);
    return 1;
}
int rgds_zc_menu_active(void){return (__atomic_load_n(&menu_view,__ATOMIC_ACQUIRE)&3u)!=RGDS_CLOSED;}
static void close_menu(void){
    for(unsigned i=0;i<RGDS_MENU_SOURCES;i++)menu.release[i]|=menu.held[i];
    menu.page=RGDS_CLOSED;
}
unsigned rgds_zc_menu_input(unsigned held){
    if(stopping_now())return 0;
    int was=menu.page!=RGDS_CLOSED;
    rg64_oot_local *s=current();
    unsigned touch=s?rg64_oot_local_touch_action(s,menu.page,menu.selected,menu.hud,menu.fps):0;
    unsigned effect=rgds_menu_input(&menu,0,(uint16_t)held);
    /* Apply touch on the game input thread. A simultaneous physical change
     * takes precedence; the renderer tags the tap with the displayed view. */
    if(touch&&held==0){
        uint16_t action=0;
        if(touch==RG64_LOCAL_TOUCH_OPEN&&menu.page==RGDS_CLOSED)action=RGDS_MENU;
        else if(touch==RG64_LOCAL_TOUCH_BACK&&menu.page!=RGDS_CLOSED)action=RGDS_BACK;
        else if(touch>=RG64_LOCAL_TOUCH_ROW0){
            unsigned row=touch-RG64_LOCAL_TOUCH_ROW0;
            if((menu.page==RGDS_MAIN&&row<RGDS_ROWS)||(menu.page==RGDS_CONFIRM_EXIT&&row<2)){
                menu.selected=row;action=RGDS_OK;
            }
        }
        if(action){
            effect|=rgds_menu_input(&menu,1,action);
            effect|=rgds_menu_input(&menu,1,0);
            fprintf(stderr,"[rgds-touch] action=%u page=%u row=%u fps=%u\n",touch,menu.page,menu.selected,menu.fps);
        }
    }
    if((effect&RGDS_EXIT)||(s&&rg64_oot_local_quit_requested(s))){
        close_menu();
        if(!quit_sent){quit_sent=1;port_ss_quit_request();}
    }
    if(effect&RGDS_CHANGED){
        if(menu.settings_path&&!rgds_menu_store(&menu))
            fprintf(stderr,"[rgds-native] could not persist menu settings\n");
    }
    if(!was&&menu.page!=RGDS_CLOSED)miyoo_rumble_off();
    publish_menu();
    if(was&&menu.page==RGDS_CLOSED)port_options_save();
    return rgds_menu_blocked(&menu,0);
}
/* Existing internal game hook compatibility, not the renderer IPC API.
 * Physical input feeds full snapshots directly. */
void rgds_zc_menu_toggle(void){
    uint16_t held=menu.held[0];
    rgds_zc_menu_input(held|RGDS_MENU);rgds_zc_menu_input(held);
}
void rgds_zc_menu_close(void){
    if(menu.page!=RGDS_CLOSED){
        close_menu();publish_menu();port_options_save();
    }
}
void rgds_zc_menu_key(int key){
    unsigned bit=0;
    switch(key){
    case MENU_K_UP:bit=RGDS_UP;break;case MENU_K_DOWN:bit=RGDS_DOWN;break;
    case MENU_K_LEFT:bit=RGDS_LEFT;break;case MENU_K_RIGHT:bit=RGDS_RIGHT;break;
    case MENU_K_A:bit=RGDS_OK;break;case MENU_K_CLOSE:bit=RGDS_BACK;break;
    default:return;
    }
    uint16_t held=menu.held[0];
    rgds_zc_menu_input(held|bit);rgds_zc_menu_input(held);
}
void *Port_ZcJpegScratch(void){
    /* Jpeg_Decode only passes this pointer to the CPU Jpeg_CopyToZbuffer
       pixel loop. It is not an RSP address or a display-list resource.
       Allocate outside game sections rather than alias the GPU's depth. */
    if(!jpeg_scratch)jpeg_scratch=malloc(320u*240u*2u);
    if(!jpeg_scratch)rgds_zc_ownership_failure("JPEG scratch allocation");
    memset(jpeg_scratch,0,320u*240u*2u);
    fprintf(stderr,"[rgds-jpeg] decode=%u private_scratch_bytes=153600 tasks=%u\n",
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
    fprintf(stderr,"[rgds-scene] ns=%llu scene=%d room=%d pause=%d game_frame=%u tasks=%u\n",
        (unsigned long long)ns,scene,room,pause,frame,__atomic_load_n(&submitted,__ATOMIC_ACQUIRE));
}

/* Reuse the existing geometry interpolator and fixed-width pose
 * exporter. The synchronous graphics-owner call borrows only these
 * records. No guest mapping, process, socket or full RAM copy. */
static int submit_pose(rg64_oot_local *s,const void *dl,uint32_t *commands){
    static FiRepl *repl,*second;
    static int pair_setting=-1,live_setting=-1;
    static rg64_fi_packet *packets[2];
    static unsigned phase,last_mode;
    uint32_t state=__atomic_load_n(&menu_view,__ATOMIC_ACQUIRE);
    unsigned mode=(state>>6)&3u;
    if(mode!=last_mode){phase=0;last_mode=mode;}
    int cs,ps;
    if(!rgds_zc_want_fi()||mode>2){fi_off++;goto canonical;}
    if(!port_fi_enabled){fi_disabled++;goto canonical;}
    if(!port_fi_pair(dl,&cs,&ps)){fi_no_pair++;goto canonical;}
    if(cs==ps){fi_cut++;goto canonical;}
    uintptr_t addr=(uintptr_t)dl;
    if(addr>UINT32_MAX||addr<RG64_FI_BASE||addr>=guest_end){fi_bad_export++;goto canonical;}
    if(!repl)repl=calloc(1,sizeof *repl);
    unsigned mask=mode==2?3u:(phase?2u:1u);
    if(pair_setting<0){const char *v=getenv("RGDS_NATIVE_FI_PAIR");pair_setting=!v||strcmp(v,"0");}
    if(live_setting<0){const char *v=getenv("RGDS_NATIVE_FI_PACK_LIVE");live_setting=!v||strcmp(v,"0");}
    int paired=mask==3&&pair_setting&&repl;
    if(paired&&!second)second=calloc(1,sizeof *second);
    paired=paired&&second;
    if(paired){
        uint64_t t=fi_clock();port_fi_build_pair(cs,ps,repl,second);
        fi_build_ns+=fi_clock()-t;fi_build_count+=2;fi_pair_builds++;
    }
    for(unsigned i=0;i<2;i++)if(mask&(1u<<i)){
        if(!packets[i])packets[i]=malloc(sizeof *packets[i]);
        if(!repl||!packets[i]){
            __atomic_store_n(&fi_alloc_failed,1,__ATOMIC_RELEASE);
            fprintf(stderr,"[rgds-native-fi] pose allocation failed; canonical fallback\n");goto canonical;
        }
        FiRepl *pose=paired&&i==1?second:repl;
        if(!paired){uint64_t t=fi_clock();port_fi_build(cs,ps,(float)(i+1)/3.0f,pose);fi_build_ns+=fi_clock()-t;fi_build_count++;}
        uint64_t t=fi_clock();
        int packed=live_setting?rgds_fi_pack_live(pose,(uint32_t)addr,guest_end,i+1,packets[i]):
                                rgds_fi_pack(pose,(uint32_t)addr,guest_end,i+1,packets[i]);
        fi_pack_ns+=fi_clock()-t;fi_pack_count++;
        if(!packed||!(packets[i]->matrices||packets[i]->skins||packets[i]->tiles||packets[i]->commands)){fi_bad_export++;goto canonical;}
    }
    if(mode==1)phase^=1u;
    fi_sent++;
    uint64_t t=fi_clock();
    int ok=rg64_oot_local_task_fi(s,addr,commands,mode==2?60:30,
        mask&1?packets[0]:NULL,mask&2?packets[1]:NULL,sizeof *packets[0]);
    fi_call_ns+=fi_clock()-t;return ok;
canonical:
    phase=0;return rg64_oot_local_task(s,(uintptr_t)dl,commands);
}
int rgds_zc_submit(const void *dl_ptr,uint32_t *commands){
    if(!commands)return 0;
    *commands=0;
    if(stopping_now())return 1;
    rg64_oot_local *s=current();
    if(!s||!submit_pose(s,dl_ptr,commands)){
        fatal_graphics("task");return 0;
    }
    uint32_t count=__atomic_add_fetch(&submitted,1,__ATOMIC_RELEASE);
    if(count==1||count%120==0){
        rg64_oot_local_stats r;
        if(!rg64_oot_local_get_stats(s,&r)){fatal_graphics("stats");return 0;}
        fprintf(stderr,"[rgds-native] tasks=%llu presents=%llu swaps=%llu readbacks=%llu depth=%llu color_sync=%llu menu=%llu\n",
            (unsigned long long)r.tasks,(unsigned long long)r.submitted_presents,
            (unsigned long long)r.swaps,(unsigned long long)r.gpu.readbacks,
            (unsigned long long)r.depth_queries,(unsigned long long)r.color_syncs,(unsigned long long)r.menu_swaps);
        fprintf(stderr,"[rgds-native-draw] tasks=%u draws=%llu triangles=%llu uploaded_bytes=%llu\n",count,
            (unsigned long long)r.gpu.draw_calls,(unsigned long long)r.gpu.triangles,(unsigned long long)r.gpu.upload_bytes);
        fprintf(stderr,"[rgds-fi-cost] builds=%llu paired_groups=%llu build_avg_ms=%.3f pack_avg_ms=%.3f owner_call_avg_ms=%.3f\n",
            (unsigned long long)fi_build_count,(unsigned long long)fi_pair_builds,
            fi_build_count?fi_build_ns/1e6/fi_build_count:0,fi_pack_count?fi_pack_ns/1e6/fi_pack_count:0,
            fi_sent?fi_call_ns/1e6/fi_sent:0);
        fprintf(stderr,"[rgds-fi-export] off=%llu disabled=%llu no_pair=%llu cut=%llu bad_export=%llu sent=%llu\n",
            (unsigned long long)fi_off,(unsigned long long)fi_disabled,(unsigned long long)fi_no_pair,
            (unsigned long long)fi_cut,(unsigned long long)fi_bad_export,(unsigned long long)fi_sent);
    }
    return 1;
}
void rgds_zc_vi(const void *fb,int blank){
    rg64_oot_local *s=current();
    if(s&&!stopping_now()&&!rg64_oot_local_vi(s,blank?0:(uintptr_t)fb))
        fatal_graphics("VI");
}
void rgds_zc_shutdown(void){
    if(__atomic_exchange_n(&stopping,1,__ATOMIC_ACQ_REL))return;
    rg64_oot_local *s=current();
    if(s)rg64_oot_local_stop(s);
    /* The game still has threads unwinding. Do not free a published
     * object or unmap guest RAM until process exit. The GLES owner is
     * joined and video resources released here, not by a signal handler. */
}
void Port_ZcDepthWords(const void *zram,const int xy[][2],unsigned count,unsigned short *out){
    rg64_oot_local *s=current();
    uint32_t words[RG64_OOT_DEPTH_MAX];
    if(!out||!count||count>RG64_OOT_DEPTH_MAX||!s||
       !rg64_oot_local_depth(s,(uintptr_t)zram,xy,count,words))
        rgds_zc_ownership_failure("CPU depth batch");
    for(unsigned i=0;i<count;i++)out[i]=(uint16_t)words[i];
}
unsigned short rgds_zc_zread(const void *zram,int x,int y){
    if(x<0||x>=320||y<0||y>=240)return 0;
    const int xy[][2]={{x,y}};uint32_t word;
    rg64_oot_local *s=current();
    if(!s||!rg64_oot_local_depth(s,(uintptr_t)zram,xy,1,&word)){
        fatal_graphics("CPU depth sample");return 0;
    }
    return __builtin_bswap16((uint16_t)word);
}
void Port_ZcColorRead(const void *address,unsigned bytes){
    rg64_oot_local *s=current();
    if(address&&bytes&&(!s||!rg64_oot_local_sync(s,(uintptr_t)address,bytes)))
        fatal_graphics("CPU color synchronization");
}
void Port_ZcColorWritten(const void *address,unsigned bytes){
    rg64_oot_local *s=current();
    if(address&&bytes&&(!s||!rg64_oot_local_invalidate(s,(uintptr_t)address,bytes)))
        fatal_graphics("CPU color invalidation");
}
#endif
