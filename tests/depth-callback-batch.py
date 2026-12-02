#!/usr/bin/env python3
"""Compile and run the actual generated callback, not a second implementation."""
import ast
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
patch = runpy.run_path(str(root / "tools/oot-depth-callback.py"))
# Extract the real existing generated light batch from the zero-copy patch.
source = ast.parse((root / "tools/oot-zc-patch.py").read_text())
batch = next(ast.literal_eval(n.value) for n in source.body
             if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "batch" for t in n.targets))
generated = patch["patch_lights"](batch + "void Lights_DrawGlow(PlayState* play) { (void)play; }\n")
if len(sys.argv) > 1:
    env = (Path(sys.argv[1]) / "src/code/z_kankyo.c").read_text()
    env = patch["patch_environment"](env)
    start = env.index("void Environment_GraphCallback(")
    end = env.index("\nvoid Environment_Init(", start)
    callback = env[start:end]
else:
    callback = patch["patch_environment"]("""void Environment_GraphCallback(UNUSED GraphicsContext* gfxCtx, void* param) {
    PlayState* play = (PlayState*)param;

    sSunScreenDepth = Environment_GetPixelDepth(sSunDepthTestX, sSunDepthTestY);
    Lights_GlowCheck(play);
}
""")
preamble = r"""
#include <assert.h>
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef int32_t s32;
typedef uint16_t u16;
typedef float f32;
typedef struct { float x,y,z; } Vec3f;
typedef struct { float x,y,z; int drawGlow; } LightPoint;
typedef struct { int type; struct { LightPoint point; } params; } LightInfo;
typedef struct LightNode { LightInfo* info; struct LightNode* next; } LightNode;
typedef struct { struct { LightNode* listHead; } lightCtx; } PlayState;
typedef int GraphicsContext;
#define UNUSED __attribute__((unused))
#define LIGHT_POINT_GLOW 1
#define SCREEN_WIDTH 320
#define SCREEN_HEIGHT 240
#define G_MAXZ 1023
#define true 1
#define false 0
static u16 sSunScreenDepth;
static int sSunDepthTestX, sSunDepthTestY;
static u16 gZBuffer[240][320];
int port_opt_halo_folga=100;
static int batch_enabled=1, combined=0, calls, samples, seen_scalar;
int Port_ZcDepthBatchEnabled(void){return batch_enabled;}
int Port_ZcDepthCallbackBatchEnabled(void){return batch_enabled&&combined;}
static u16 word(int x,int y){
    return (u16)((x<160?0xe000:0x2000)+((x*31+y*17)&0xfff));
}
static u16 Environment_GetPixelDepth(s32 x,s32 y){
    if(x<0||x>=320||y<0||y>=240)return 0;
    calls++;samples++;return word(x,y);
}
static s32 Environment_ZBufValToFixedPoint(s32 v){return v;}
static void Actor_ProjectPos(PlayState* p, Vec3f* pos, Vec3f* dest, f32* inv){
    (void)p;*dest=*pos;*inv=0.125f;
}
void Port_ZcDepthWords(const void* zram,const int (*xy)[2],unsigned n,unsigned short* out){
    assert(zram==gZBuffer&&n>0&&n<=32);
    calls++;samples+=n;
    for(unsigned i=0;i<n;i++){
        assert(xy[i][0]>=0&&xy[i][0]<320&&xy[i][1]>=0&&xy[i][1]<240);
        out[i]=word(xy[i][0],xy[i][1]);
    }
}
static void Zc_Lights_GlowCheckScalar(PlayState* p){(void)p;seen_scalar++;}
"""
fixture = r"""
static void compare(int n, int sx, int sy){
    LightInfo lights[70]; LightNode nodes[70]; int expected[70];
    memset(lights,0,sizeof lights);
    for(int i=0;i<n;i++){
        lights[i].type=LIGHT_POINT_GLOW;
        lights[i].params.point=(LightPoint){.x=(float)(i%7)-3,.y=(float)(i%5)-2,.z=i%2?2.f:3.f,.drawGlow=1};
        nodes[i]=(LightNode){&lights[i],i+1<n?&nodes[i+1]:NULL};
    }
    PlayState p={.lightCtx={n?nodes:NULL}};
    sSunDepthTestX=sx;sSunDepthTestY=sy;combined=0;calls=samples=0;
    Environment_GraphCallback(NULL,&p);
    u16 sun=sSunScreenDepth;int base_calls=calls,base_samples=samples;
    int visible=0,hidden=0;
    for(int i=0;i<n;i++){
        expected[i]=lights[i].params.point.drawGlow;
        visible+=!!expected[i];hidden+=!expected[i];
        lights[i].params.point.drawGlow=0;
    }
    if(n>=7)assert(visible&&hidden);
    combined=1;calls=samples=0;
    Environment_GraphCallback(NULL,&p);
    assert(sun==sSunScreenDepth&&samples==base_samples);
    for(int i=0;i<n;i++)assert(expected[i]==lights[i].params.point.drawGlow);
    const int valid=sx>=0&&sx<320&&sy>=0&&sy<240;
    assert(calls==(n+valid+31)/32);
    assert(calls<=base_calls);
    if(valid&&n%32!=0)assert(calls==base_calls-1);
    if(!valid)assert(sSunScreenDepth==0);
}
int main(void){
    for(int n=0;n<=65;n++){
        compare(n,30,50);compare(n,-1,240);compare(n,319,239);
    }
    PlayState p={0};batch_enabled=0;combined=1;calls=samples=0;
    sSunDepthTestX=10;sSunDepthTestY=20;Environment_GraphCallback(NULL,&p);
    assert(seen_scalar==1&&calls==1&&sSunScreenDepth==word(10,20));
    puts("native depth callback: 198 scalar-Z/lights comparisons; boundary, capacity, fallback and saved call checks");
}
"""
with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "fixture.c"
    f.write_text(preamble + generated + callback + fixture)
    exe = Path(d) / "fixture"
    subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", str(f), "-lm", "-o", str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
