#!/usr/bin/env python3
"""Combine the two synchronous Z consumers in the native OoT callback.

Apply only after oot-patch.py and oot-zc-patch.py, to generated sources.
Neither original decomp nor the old worker is modified.
"""
from pathlib import Path
import sys


def replace_once(body, old, new):
    if body.count(old) != 1:
        raise ValueError("depth callback anchor changed: " + old)
    return body.replace(old, new)


def patch_lights(body):
    # A NULL light entry is the single optional sun query. It uses the
    # same host-endian compressed Z word as Environment_GetPixelDepth.
    body = replace_once(
        body,
        "static void Zc_GlowBatch(LightPoint** lights, int (*xy)[2], s32* depths, unsigned count) {",
        "static void Zc_GlowBatch(LightPoint** lights, int (*xy)[2], s32* depths, unsigned count, u16* sunDepth) {")
    body = replace_once(
        body,
        "        s32 zBuf = (s32)words[i] << 2;",
        """        s32 zBuf;
        if (lights[i] == NULL) {
            *sunDepth = words[i];
            continue;
        }
        zBuf = (s32)words[i] << 2;""")
    body = replace_once(body, "void Lights_GlowCheck(PlayState* play) {",
                        "static void Zc_Lights_GlowCheckCombined(PlayState* play, s32 sunX, s32 sunY, u16* sunDepth) {")
    body = replace_once(body, """    if (!Port_ZcDepthBatchEnabled()) {
        Zc_Lights_GlowCheckScalar(play);
        return;
    }
""", """    if (sunDepth != NULL) {
        /* rgds_zc_zread returns zero for out-of-range coordinates. */
        if (sunX >= 0 && sunX < SCREEN_WIDTH && sunY >= 0 && sunY < SCREEN_HEIGHT) {
            lights[count] = NULL;
            xy[count][0] = sunX;
            xy[count][1] = sunY;
            depths[count] = 0;
            count++;
        } else {
            *sunDepth = 0;
        }
    }
""")
    old = "Zc_GlowBatch(lights, xy, depths, count);"
    if body.count(old) != 2:
        raise ValueError("expected the full and tail glow batches")
    body = body.replace(old, "Zc_GlowBatch(lights, xy, depths, count, sunDepth);")
    anchor = "void Lights_DrawGlow(PlayState* play) {"
    return replace_once(body, anchor, """void Lights_GlowCheck(PlayState* play) {
    if (!Port_ZcDepthBatchEnabled()) {
        Zc_Lights_GlowCheckScalar(play);
        return;
    }
    Zc_Lights_GlowCheckCombined(play, 0, 0, NULL);
}

void Port_ZcSunAndGlow(PlayState* play, s32 x, s32 y, u16* sunDepth) {
    Zc_Lights_GlowCheckCombined(play, x, y, sunDepth);
}

""" + anchor)


def patch_environment(body):
    return replace_once(body, """    sSunScreenDepth = Environment_GetPixelDepth(sSunDepthTestX, sSunDepthTestY);
    Lights_GlowCheck(play);""", """    extern int Port_ZcDepthCallbackBatchEnabled(void);
    extern void Port_ZcSunAndGlow(PlayState*, s32, s32, u16*);
    if (Port_ZcDepthCallbackBatchEnabled()) {
        Port_ZcSunAndGlow(play, sSunDepthTestX, sSunDepthTestY, &sSunScreenDepth);
    } else {
        sSunScreenDepth = Environment_GetPixelDepth(sSunDepthTestX, sSunDepthTestY);
        Lights_GlowCheck(play);
    }""")


def apply(tree):
    lights = tree / "src/code/z_lights.c"
    env = tree / "src/code/z_kankyo.c"
    # Validate both anchors before writing either generated file.
    l = patch_lights(lights.read_text())
    e = patch_environment(env.read_text())
    lights.write_text(l)
    env.write_text(e)
    print("native depth: exact combined sun/glow callback (optional A/B)")


if __name__ == "__main__":
    apply(Path(sys.argv[1]))
