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
