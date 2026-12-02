#!/usr/bin/env python3
"""Compile the real patched portrait functions without ROM-generated headers.

The full overlay requires extracted icon assets. This CI-only translation
unit is an exact source excerpt, not a fake overlay or a replacement used
in the private game build. Use the donor's real type/graphics headers.
"""
from pathlib import Path
import hashlib
import sys

tree = Path(sys.argv[1])
overlay = tree / "src/overlays/misc/ovl_kaleido_scope"
src = overlay / "z_kaleido_scope.c"
body = src.read_text()
first_asset = '#include "assets/textures/icon_item_static/icon_item_static.h"'
start = "void KaleidoScope_SetupPlayerPreRender(PlayState* play) {"
end = "Gfx* KaleidoScope_QuadTextureIA4("
state = "static PreRender sPlayerPreRender;"
for anchor in (first_asset, start, end, state):
    if body.count(anchor) != 1:
        raise SystemExit(f"unexpected portrait source anchor: {anchor}")
prefix = body[:body.index(first_asset)]
functions = body[body.index(start):body.index(end)]
if not all(x in functions for x in (
    "0x5A434007", "Port_GfxIdle();", "KaleidoScope_ProcessPlayerPreRender(void)"
)):
    raise SystemExit("portrait patch is not present")
if "PreRender_DrawCoverage(&sPlayerPreRender" in functions:
    raise SystemExit("legacy portrait coverage pass was not removed")
out = overlay / "zc_ci_kaleido_probe.c"
out.write_text(prefix + "\n" + state + "\n\n" + functions)
print("ROM-free portrait excerpt SHA256:", hashlib.sha256(functions.encode()).hexdigest())
print("Compiled scope: setup/process functions only; the full overlay is validated in the private game build.")


# Exact light-depth callback excerpt, without the unrelated generated
# fairy model header used by Lights_DrawGlow.
src = tree / "src/code/z_lights.c"
body = src.read_text()
first_asset = '#include "assets/objects/gameplay_keep/fairy_skel.h"'
start = "static void Zc_Lights_GlowCheckScalar(PlayState* play) {"
end = "void Lights_DrawGlow(PlayState* play) {"
for anchor in (first_asset, start, end):
    if body.count(anchor) != 1:
        raise SystemExit(f"unexpected light-depth anchor: {anchor}")
prefix = body[:body.index(first_asset)]
functions = body[body.index(start):body.index(end)]
if "Port_ZcDepthWords" not in functions or "Zc_GlowBatch" not in functions:
    raise SystemExit("depth batch patch missing")
# The donor's generic patch prepends interpolation declarations. These
# public headers declare the original math, actor and environment helpers.
(tree / "src/code/zc_ci_lights_probe.c").write_text(prefix + "\n" + functions)
print("ROM-free light-depth excerpt SHA256:", hashlib.sha256(functions.encode()).hexdigest())
