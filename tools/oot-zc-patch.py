#!/usr/bin/env python3
"""Install explicit CPU framebuffer ownership boundaries in the generated tree."""
from pathlib import Path
import sys

donor, tree = map(Path, sys.argv[1:])
rel = Path("src/code/PreRender.c")
dst = tree / rel
src = dst if dst.exists() else donor / rel
body = src.read_text()
anchor = "void PreRender_ApplyFilters(PreRender* this) {"
if body.count(anchor) != 1:
    raise SystemExit("PreRender_ApplyFilters changed; refusing to patch")
body = body.replace(anchor, "static void Zc_PreRender_ApplyFilters(PreRender* this) {")
body += """
extern void Port_GfxIdle(void);
extern void Port_ZcColorRead(void* ptr, unsigned bytes);
extern void Port_ZcColorWritten(void* ptr, unsigned bytes);
void PreRender_ApplyFilters(PreRender* this) {
    if (this->fbufSave != 0 && this->cvgSave != 0 &&
        this->width > 0 && this->width <= 320 &&
        this->height > 0 && this->height <= 240) {
        unsigned pixels = (unsigned)this->width * (unsigned)this->height;
        Port_GfxIdle();
        Port_ZcColorRead(this->fbufSave, pixels * 2);
        Port_ZcColorRead(this->cvgSave, pixels);
        Zc_PreRender_ApplyFilters(this);
        Port_ZcColorWritten(this->fbufSave, pixels * 2);
        return;
    }
    Zc_PreRender_ApplyFilters(this);
}
"""
dst.parent.mkdir(parents=True, exist_ok=True)
dst.write_text(body)
print("zero-copy: patched CPU PreRender framebuffer boundary")


# The pinned OoT pause/transition background path deliberately reuses the
# Z buffer as an RGBA16 image. Emit explicit GPU-resident copy commands
# rather than 40+ framebuffer-to-TMEM strips. Preserve the original code
# as a diagnostic option (RGDS_ZC_PAUSE_FAST=0).
rel = Path("src/code/z_play.c")
dst = tree / rel
if not dst.is_file():
    raise SystemExit("expected generated z_play.c from oot-patch.py")
body = dst.read_text()
condition = ("Port_ZcPauseFast() && this->pauseBgPreRender.width == 320 && "
             "this->pauseBgPreRender.height == 240 && this->pauseBgPreRender.fbuf != 0 && "
             "this->pauseBgPreRender.fbufSave != 0")
body = "extern int Port_ZcPauseFast(void);\n" + body

def replace_once(old, new):
    global body
    if body.count(old) != 1:
        raise SystemExit("zero-copy pause patch anchor changed: " + old)
    body = body.replace(old, new)

for direction in ("Save", "Restore"):
    old = f"PreRender_{direction}Framebuffer(&this->pauseBgPreRender, &gfxP);"
    source = "fbuf" if direction == "Save" else "fbufSave"
    dest = "fbufSave" if direction == "Save" else "fbuf"
    tag = "0x5A434003" if direction == "Save" else "0x5A434002"
    replace_once(old, f"""if ({condition}) {{
                gfxP->words.w0 = (u32)(uintptr_t)this->pauseBgPreRender.{source} & 0xFFFFFF;
                gfxP->words.w1 = 0x5A434001;
                gfxP++;
                gfxP->words.w0 = (u32)(uintptr_t)this->pauseBgPreRender.{dest} & 0xFFFFFF;
                gfxP->words.w1 = {tag};
                gfxP++;
                gDPPipeSync(gfxP++);
                gDPSetColorImage(gfxP++, G_IM_FMT_RGBA, G_IM_SIZ_16b, 320, this->pauseBgPreRender.fbuf);
                gDPSetScissor(gfxP++, G_SC_NON_INTERLACE, 0, 0, 320, 240);
            }} else {{
                {old}
            }}""")
# The GPU preview does not model exact N64 coverage. Do not generate the
# destructive I8 coverage pass for this one pause background, nor run
# the CPU AA filter on nonexistent coverage. Player preview and other
# PreRender users retain their own paths; their compatibility is unproven.
for name in ("DrawCoverage", "ApplyFilters"):
    args = "&this->pauseBgPreRender, &gfxP" if name == "DrawCoverage" else "&this->pauseBgPreRender"
    old = f"PreRender_{name}({args});"
    replace_once(old, f"if (!({condition})) {{ {old} }}")
dst.write_text(body)
print("zero-copy: GPU-resident pause copies, explicit coverage approximation")


# The equipment portrait uses two adjacent 64x112 images INSIDE the
# main framebuffer address range. Declare their lifetime explicitly:
# the renderer uses private GPU surfaces, never overlapping VI aliases.
# The depth clear occurs before the game's SETZIMG, so pass both addresses
# at the beginning, rather than deducing the role from old RDP state.
dst = tree / "src/code/z_player_lib.c"
body = dst.read_text()
body = '#include "buffers.h"\n' + body
replace_once(
    "    POLY_OPA_DISP->words.w0 = 0; /* port: comeco do Link do menu (gfx_hires.c) */\n"
    "    POLY_OPA_DISP->words.w1 = 0x54585437;\n"
    "    POLY_OPA_DISP++;\n",
    """    if (width == 64 && height == 112) {
        POLY_OPA_DISP->words.w0 = (u32)(uintptr_t)depthFrameBuffer & 0xFFFFFF;
        POLY_OPA_DISP->words.w1 = 0x5A434004;
        POLY_OPA_DISP++;
        POLY_OPA_DISP->words.w0 = (u32)(uintptr_t)colorFrameBuffer & 0xFFFFFF;
        POLY_OPA_DISP->words.w1 = 0x5A434005;
        POLY_OPA_DISP++;
    }
""")
replace_once(
    "    POLY_XLU_DISP->words.w0 = 0; /* port: fim do Link do menu (a lista translucida vem depois da opaca) */\n"
    "    POLY_XLU_DISP->words.w1 = 0x54585438;\n"
    "    POLY_XLU_DISP++;\n",
    """    if (width == 64 && height == 112) {
        POLY_XLU_DISP->words.w0 = 0;
        POLY_XLU_DISP->words.w1 = 0x5A434006;
        POLY_XLU_DISP++;
        gDPPipeSync(POLY_XLU_DISP++);
        gDPSetColorImage(POLY_XLU_DISP++, G_IM_FMT_RGBA, G_IM_SIZ_16b, SCREEN_WIDTH,
                         play->state.gfxCtx->curFrameBuffer);
        gDPSetDepthImage(POLY_XLU_DISP++, gZBuffer);
        gDPSetScissor(POLY_XLU_DISP++, G_SC_NON_INTERLACE, 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT);
    }
""")
dst.write_text(body)

dst = tree / "src/overlays/misc/ovl_kaleido_scope/z_kaleido_scope.c"
body = "extern void Port_GfxIdle(void);\n" + dst.read_text()
# Existing donor marker identifies the actual destination texture. Replace
# the copy and coverage render with one bounded 14 KiB preview export.
# The CPU coverage interpolation cannot consume GPU-private depth/coverage.
# Skip just this approximation, not arbitrary CPU framebuffer filters.
replace_once(
    "    gfx->words.w0 = (u32)(uintptr_t)sPlayerPreRender.fbufSave & 0xFFFFFF; /* port: textura do Link do menu */\n"
    "    gfx->words.w1 = 0x54585439;\n"
    "    gfx++;\n"
    "    PreRender_SaveFramebuffer(&sPlayerPreRender, &gfx);\n"
    "    PreRender_DrawCoverage(&sPlayerPreRender, &gfx);\n",
    """    gfx->words.w0 = (u32)(uintptr_t)sPlayerPreRender.fbufSave & 0xFFFFFF;
    gfx->words.w1 = 0x5A434007;
    gfx++;
""")
replace_once("    PreRender_ApplyFilters(&sPlayerPreRender);\n",
             "    Port_GfxIdle(); /* GPU portrait export complete; no CPU coverage pass */\n")
dst.write_text(body)
print("zero-copy: isolated 64x112 player portrait and explicit texture ownership")


# Room_DecodeJpeg uses gZBuffer only as CPU work storage. Jpeg_Decode
# never submits its zbuffer pointer to the RSP (the JPEG work buffer is
# separate). Keep this scratch allocation entirely outside GPU ownership.
# The decoded image still goes to the original room buffer in guest RAM.
dst = tree / "src/code/z_room.c"
body = dst.read_text()
body = ("extern void Port_GfxIdle(void);\n"
        "extern void *Port_ZcJpegScratch(void);\n"
        "extern void Port_ZcColorWritten(const void *ptr, unsigned bytes);\n" + body)
replace_once("s32 Room_DecodeJpeg(void* data) {\n    OSTime time;\n",
             "s32 Room_DecodeJpeg(void* data) {\n    OSTime time;\n    void* zcScratch;\n")
replace_once("        if (!Jpeg_Decode(data, gZBuffer, gGfxSPTaskOutputBuffer, sizeof(gGfxSPTaskOutputBuffer))) {",
             "        Port_GfxIdle();\n"
             "        zcScratch = Port_ZcJpegScratch();\n"
             "        if (!Jpeg_Decode(data, zcScratch, gGfxSPTaskOutputBuffer, sizeof(gGfxSPTaskOutputBuffer))) {")
replace_once("            bcopy(gZBuffer, data, sizeof(u16[SCREEN_HEIGHT][SCREEN_WIDTH]));",
             "            bcopy(zcScratch, data, sizeof(u16[SCREEN_HEIGHT][SCREEN_WIDTH]));\n"
             "            Port_ZcColorWritten(data, sizeof(u16[SCREEN_HEIGHT][SCREEN_WIDTH]));")
dst.write_text(body)

# Timestamp scene/room/pause transitions in the same monotonic clock
# domain as worker VI events. No per-frame disk logging.
dst = tree / "src/code/z_play.c"
body = "extern void Port_ZcTraceScene(int, int, int, unsigned);\n" + dst.read_text()
replace_once("    Play_Draw(this);\n",
             "    Port_ZcTraceScene(this->sceneId, this->roomCtx.curRoom.num, this->pauseCtx.state, this->gameplayFrames);\n"
             "    Play_Draw(this);\n")
dst.write_text(body)
print("zero-copy: separate CPU JPEG scratch and scene-labeled trace")


# Batch the exact projected samples of the point-light visibility callback.
# The original callback compares compressed N64 Z values against wZ. Keep
# this arithmetic, list traversal, visibility reset and halo tolerance.
# No depth approximation; all samples in a batch see one worker epoch.
dst = tree / "src/code/z_lights.c"
body = dst.read_text()
start = "void Lights_GlowCheck(PlayState* play) {"
end = "void Lights_DrawGlow(PlayState* play) {"
if body.count(start) != 1 or body.count(end) != 1:
    raise SystemExit("unexpected light callback anchors")
i, j = body.index(start), body.index(end)
old = body[i:j]
if "gx_hr_zread" not in old or "port_opt_halo_folga" not in old:
    raise SystemExit("expected donor light-depth patch missing")
original = old.replace(start, "static void Zc_Lights_GlowCheckScalar(PlayState* play) {", 1)
batch = """extern void Port_ZcDepthWords(const void*, const int (*)[2], unsigned, unsigned short*);
extern int Port_ZcDepthBatchEnabled(void);
extern int port_opt_halo_folga;

static void Zc_GlowBatch(LightPoint** lights, int (*xy)[2], s32* depths, unsigned count) {
    unsigned short words[32];
    unsigned i;
    if (count == 0) return;
    Port_ZcDepthWords(gZBuffer, (const int (*)[2])xy, count, words);
    for (i = 0; i < count; i++) {
        s32 zBuf = (s32)words[i] << 2;
        if (depths[i] < (Environment_ZBufValToFixedPoint(zBuf) >> 3) + port_opt_halo_folga) {
            lights[i]->drawGlow = true;
        }
    }
}
void Lights_GlowCheck(PlayState* play) {
    LightNode* node = play->lightCtx.listHead;
    LightPoint* lights[32];
    int xy[32][2];
    s32 depths[32];
    unsigned count = 0;
    if (!Port_ZcDepthBatchEnabled()) {
        Zc_Lights_GlowCheckScalar(play);
        return;
    }
    while (node != NULL) {
        LightPoint* params = &node->info->params.point;
        if (node->info->type == LIGHT_POINT_GLOW) {
            Vec3f pos;
            Vec3f multDest;
            f32 cappedInvWDest;
            f32 wX, wY;
            s32 x, y;
            pos.x = params->x;
            pos.y = params->y;
            pos.z = params->z;
            Actor_ProjectPos(play, &pos, &multDest, &cappedInvWDest);
            params->drawGlow = false;
            wX = multDest.x * cappedInvWDest;
            wY = multDest.y * cappedInvWDest;
            if ((multDest.z > 1.0f) && (fabsf(wX) < 1.0f) && (fabsf(wY) < 1.0f)) {
                x = (s32)((wX * (SCREEN_WIDTH / 2)) + (SCREEN_WIDTH / 2));
                y = (s32)((wY * -(SCREEN_HEIGHT / 2)) + (SCREEN_HEIGHT / 2));
                if (x >= 0 && x < SCREEN_WIDTH && y >= 0 && y < SCREEN_HEIGHT) {
                    lights[count] = params;
                    xy[count][0] = x;
                    xy[count][1] = y;
                    depths[count] = (s32)((multDest.z * cappedInvWDest) * ((G_MAXZ / 2) * 32)) + ((G_MAXZ / 2) * 32);
                    count++;
                    if (count == 32) {
                        Zc_GlowBatch(lights, xy, depths, count);
                        count = 0;
                    }
                }
            }
        }
        node = node->next;
    }
    Zc_GlowBatch(lights, xy, depths, count);
}

"""
dst.write_text(body[:i] + original + batch + body[j:])
print("zero-copy: exact batched point-light depth samples")
