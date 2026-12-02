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
