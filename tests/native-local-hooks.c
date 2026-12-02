#include "rgds/launch_guard.h"
/* ROM-free integration through the actual game's port/rgds hooks.
 * Only application callbacks (options, quit, rumble, trig) are fixtures.
 * Guest memory, Gfx relocation, DSO, renderer, VI and menu are real.
 */
#define _GNU_SOURCE
#include "rgds/zero_copy.h"
#include "miyoo/miyoo.h"
#include "frame_interp.h"
#include "rgds_menu.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <time.h>
#include <unistd.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"local hook line %d: %s\n",__LINE__,#x);return 1;}}while(0)

int port_rgds_fps_mode=2,miyoo_opt_perf;
static int saved,quit,rumble;
void port_options_save(void){saved++;}
void port_ss_quit_request(void){quit++;}
void miyoo_rumble_off(void){rumble++;}
float Math_SinS(int16_t a){return sinf((float)a*3.14159265358979323846f/32768.0f);}
float Math_CosS(int16_t a){return cosf((float)a*3.14159265358979323846f/32768.0f);}

extern char _end[],__rgds_zc_data_page_end[],__rgds_zc_bss_page_end[];
static unsigned char framebuffer[320*240*2] __attribute__((section("game_bss"),aligned(8)));
typedef struct {uint32_t w0,w1;} GfxWord;
static GfxWord dl[] __attribute__((section("game_data"),aligned(8)))={
    {0xff10013fu,0},{0xef300000u,0},{0xf7000000u,0xf801f801u},
    {0xf6000000u|(1276u<<12)|956u,0},{0xdf000000u,0}
};
static const struct {unsigned long site,value;} address_record
    __attribute__((used,section(".oot_gfx_fixups"),aligned(8)))={
       (unsigned long)&dl[0].w1,(unsigned long)framebuffer};
/* A symbol from the original game-side interpreter must not be interposed
 * into the DSO's private donor implementation. */
uint32_t gx_ram_end=0xdeadbeefu;
void gx_rdp_init(void){_Exit(91);}

static void tap(unsigned b){rgds_zc_menu_input(b);rgds_zc_menu_input(0);}
int main(void){
    const char* launch_log = getenv("RGDS_NATIVE_SESSION_LOG");
    if (launch_log && !strcmp(launch_log, "1") && rgds_launch_redirect_log() != 0) return 74;

    CHECK(sizeof(void*)==8&&dl[0].w1==(uintptr_t)framebuffer);
    /* The real device launcher clears host EGL overrides. Only this
       ROM-free fixture explicitly chooses Mesa surfaceless. */
    CHECK(!setenv("EGL_PLATFORM","surfaceless",1));
    CHECK(!setenv("LIBGL_ALWAYS_SOFTWARE","1",1));
    CHECK(!setenv("RGDS_NATIVE_HEADLESS","1",1));
    if(getenv("RGDS_TEST_DOBRA")&&!strcmp(getenv("RGDS_TEST_DOBRA"),"1")){
        CHECK(!setenv("RGDS_NATIVE_DOBRA","1",1)&&!setenv("RGDS_MENU_PANEL","bottom",1));
    }
    CHECK(!setenv("RGDS_ZC_WORKER","/nonexistent/worker",1));
    CHECK(!setenv("RGDS_ZC_SHARE_STATICS","1",1));
    CHECK(!rgds_zc_map_ram(4u<<20)&&!rgds_zc_prepare_statics());
    CHECK(!unsetenv("RGDS_ZC_SHARE_STATICS")&&rgds_zc_prepare_statics());
    uintptr_t high=(uintptr_t)_end;
    if(high<(uintptr_t)__rgds_zc_data_page_end)high=(uintptr_t)__rgds_zc_data_page_end;
    if(high<(uintptr_t)__rgds_zc_bss_page_end)high=(uintptr_t)__rgds_zc_bss_page_end;
    CHECK(high<=0x81000000u);
    int fi=getenv("RGDS_TEST_FI")&&!strcmp(getenv("RGDS_TEST_FI"),"1");
    CHECK(!setenv("RGDS_NATIVE_FI",fi?"1":"0",1)&&!setenv("RGDS_NATIVE_FPS","20",1));
    CHECK(!setenv("RGDS_NATIVE_HUD","0",1)); /* deterministic menu toggle in fixture */
    port_fi_enabled=rgds_zc_fi_enabled();
    CHECK(port_fi_enabled==fi&&!port_rgds_fps_mode&&!rgds_zc_want_fi());
    CHECK(rgds_zc_start((uint32_t)high));
    memset(framebuffer,0x5a,sizeof framebuffer);
    uint32_t commands=0;
    CHECK(rgds_zc_submit(dl,&commands)&&commands>0);
    rgds_zc_vi(framebuffer,0);
    CHECK(framebuffer[0]==0x5a&&framebuffer[1]==0x5a);
    Port_ZcColorRead(framebuffer,sizeof framebuffer);
    CHECK(framebuffer[0]==0xf8&&framebuffer[1]==1);
    dl[2].w1=0x07c107c1u;
    CHECK(rgds_zc_submit(dl,&commands));
    rgds_zc_vi(framebuffer,0);
    Port_ZcColorRead(framebuffer,sizeof framebuffer);
    CHECK(framebuffer[0]==7&&framebuffer[1]==0xc1);
    /* Direct depth path and original N64 compressed Z words. */
    const uintptr_t depth=0x80040000u;
    const uint32_t dz[]={0xfe000000u,(uint32_t)depth,0xff10013fu,(uint32_t)depth,0xef300000u,0,
        0xf7000000u,0xfffcfffcu,0xf6000000u|(1276u<<12)|956u,0,0xdf000000u,0};
    memcpy((void*)(uintptr_t)0x80000000u,dz,sizeof dz);
    CHECK(rgds_zc_submit((void*)(uintptr_t)0x80000000u,&commands));
    const int xy[2][2]={{160,120},{300,220}};unsigned short words[2];
    Port_ZcDepthWords((void*)depth,xy,2,words);
    CHECK(words[0]==0xfffcu&&words[1]==0xfffcu);
    CHECK(rgds_zc_zread((void*)depth,160,120)==0xfcffu);

    tap(RGDS_F);CHECK(!rgds_zc_menu_active()&&!quit);
    rgds_zc_menu_input(RGDS_F);
    CHECK(rgds_zc_menu_input(RGDS_F|RGDS_START)&RGDS_START);
    CHECK(rgds_zc_menu_active()&&rumble==1);
    rgds_zc_menu_input(RGDS_START);rgds_zc_menu_input(0);
    tap(RGDS_DOWN);tap(RGDS_RIGHT);CHECK(!rgds_zc_want_fi()&&port_rgds_fps_mode==fi);
    tap(RGDS_DOWN);tap(RGDS_OK); /* shared HUD setting */
    FILE *settings=fopen("native-menu.cfg","r");CHECK(settings);
    unsigned fps,hud;CHECK(fscanf(settings,"RGDSM1 %u %u",&fps,&hud)==2&&fps==(fi?30u:20u)&&hud==1);
    fclose(settings);
    tap(RGDS_BACK);CHECK(!rgds_zc_menu_active()&&!quit&&saved==1);
    if(fi){
        CHECK(rgds_zc_want_fi()&&port_rgds_fps_mode==1);
        miyoo_opt_perf=1; /* donor's step-1 diagnostic counter is opt-in */
        /* Real pose exporter with synthetic matrix records and actual
         * native task hook. First record/cut falls back canonically. */
        float m[16]={1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1};
        for(unsigned i=0;i<4;i++){
            m[12]=(float)i;
            Port_FiStartRecord();Port_FiMtxF(m,(void*)(uintptr_t)0x80020000u);
            Port_FiStopRecord(dl);CHECK(rgds_zc_submit(dl,&commands));
            rgds_zc_vi(framebuffer,0);
            const struct timespec wait={0,50000000};nanosleep(&wait,NULL);
        }
        CHECK(port_fi_diag.builds>0&&port_fi_diag.mtxRepl>0);
        /* Exercise target 60 as well, using the actual menu and hook path. */
        tap(RGDS_MENU);tap(RGDS_DOWN);tap(RGDS_RIGHT);tap(RGDS_BACK);
        CHECK(rgds_zc_want_fi()&&port_rgds_fps_mode==2);
        for(unsigned i=0;i<5;i++){
            m[12]=(float)(i+4);
            Port_FiStartRecord();Port_FiMtxF(m,(void*)(uintptr_t)0x80020000u);
            Port_FiStopRecord(dl);CHECK(rgds_zc_submit(dl,&commands));
            rgds_zc_vi(framebuffer,0);
            const struct timespec wait={0,55000000};nanosleep(&wait,NULL);
        }
    }
    rgds_zc_menu_input(RGDS_START);rgds_zc_menu_input(RGDS_START|RGDS_F);
    CHECK(rgds_zc_menu_active()&&rumble==(fi?3:2));
    rgds_zc_menu_input(0);
    tap(RGDS_UP);tap(RGDS_OK);CHECK(!quit); /* Exit -> NO */
    tap(RGDS_OK);CHECK(!quit&&rgds_zc_menu_active()); /* cancel */
    tap(RGDS_OK);tap(RGDS_RIGHT);tap(RGDS_OK);
    CHECK(quit==1&&saved==(fi?3:2)&&!rgds_zc_menu_active());
    rgds_zc_vi(NULL,1);
    const struct timespec delay={0,40000000};nanosleep(&delay,NULL);
    rgds_zc_shutdown();
    CHECK(gx_ram_end==0xdeadbeefu);
    puts("Actual OoT local hooks: private RAM, direct native API, canonical draw, VI, depth, shared menu and exit passed");
    return 0;
}
