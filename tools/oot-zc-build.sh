#!/bin/sh
# Local ARM32 development build. Never upload ROM-derived objects.
set -eu
umask 077
mode=build
case "$#" in
    0) ;;
    1) [ "$1" = --check-only ] || { echo "Usage: $0 [--check-only]" >&2; exit 2; }; mode=check ;;
    *) echo "Usage: $0 [--check-only]" >&2; exit 2 ;;
esac
PORT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
export PORT
# The preflight aggregates all missing inputs; it does not build the game.
if [ "$mode" = check ]; then
    exec python3 "$PORT/tools/oot-zc-preflight.py"
fi
python3 "$PORT/tools/oot-zc-preflight.py" || exit 2
# Normalize before allowing the old build driver to remove its generated files.
OUT=$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$OUT")
export OUT
python3 - "$OUT" "$ROOT" "$OOT" "$PORT" "$RGDS_DEPS" "$RGDS64_SOURCE" <<'PY'
import pathlib, sys
out = pathlib.Path(sys.argv[1]).resolve()
protected = [pathlib.Path(x).resolve() for x in sys.argv[2:]]
if out == pathlib.Path("/") or any(out == p or out in p.parents for p in protected):
    raise SystemExit("Refusing to use a protected path as build output")
if any(p in out.parents for p in protected[1:]):
    raise SystemExit("Use a separate output outside the source/dependency checkouts")
PY
if [ -e "$OUT" ]; then
    [ -d "$OUT" ] && [ -f "$OUT/.oot-zc-build" ] || {
        echo "Refusing to use existing non-ZC output" >&2; exit 2;
    }
else
    mkdir -p "$OUT"
    : > "$OUT/.oot-zc-build"
fi
# The marker is never sufficient to reuse an old successful executable.
rm -f "$OUT/oot-zc" "$OUT/zc-build-provenance.txt" "$OUT/zc-build-status.txt"
pin=0a4507b9c20202bc793f7d1012250ddd3aeb3d4c
actual=$(git -C "$RGDS64_SOURCE" rev-parse HEAD)
export TARGET_RGDS=1 TARGET_RGDS_ZC=1 HOST32=0
# The user already has the native audio helper; do not rebuild it here.
unset RGDS_AUDIO_CC
if [ -n "${RGDS_ZC_SWAPMAP:-}" ]; then
    cp "$RGDS_ZC_SWAPMAP" "$OUT/oot_swapmap.bin"
    export SKIP_ASSETS=1
else
    unset SKIP_ASSETS
fi
# Exactly one invocation. No automatic retry, no public CI.
rc=0
sh "$PORT/tools/oot-build.sh" "$OUT/build-report.txt" > "$OUT/zc-build.log" 2>&1 || rc=$?
printf 'driver_exit=%s\n' "$rc" > "$OUT/zc-build-status.txt"
printf 'link_status=%s\n' "$(cat "$OUT/link.status" 2>/dev/null || echo not-reached)" >> "$OUT/zc-build-status.txt"
cat "$OUT/zc-build-status.txt"
if [ "$rc" != 0 ] || [ "$(cat "$OUT/link.status" 2>/dev/null || echo missing)" != 0 ] ||
   [ ! -s "$OUT/oot_headless" ] || [ ! -s "$OUT/oot_swapmap.bin" ] || [ -s "$OUT/compile_fail.txt" ]; then
    echo "Build failed. Aggregate the private zc-build.log, compile_fail.txt, log3/, link1.log, link.log, genld.txt and build-report.txt before changing code." >&2
    [ ! -f "$OUT/compile_fail.txt" ] || sed -n '1,80p' "$OUT/compile_fail.txt" >&2
    exit 1
fi
readelf -h "$OUT/oot_headless" | grep -Eq 'Machine:[[:space:]]+ARM[[:space:]]*$' || exit 1
readelf -lW "$OUT/oot_headless" > "$OUT/zc-elf-layout.txt"
if grep -q INTERP "$OUT/zc-elf-layout.txt"; then
    echo "Expected static ARM32 executable" >&2; exit 1
fi
python3 "$PORT/tools/oot-zc-layout.py" "$OUT/oot_headless" > "$OUT/zc-shared-layout.txt"
cp "$OUT/oot_headless" "$OUT/oot-zc"
{
    printf 'game=%s\n' "$(git -C "$PORT" rev-parse HEAD)"
    printf 'renderer=%s\n' "$actual"
    printf 'decomp=%s\n' "$(git -C "$OOT" rev-parse HEAD)"
    (cd "$OUT" && sha256sum oot-zc oot_swapmap.bin)
} > "$OUT/zc-build-provenance.txt"
echo "Local experimental build: $OUT/oot-zc"
