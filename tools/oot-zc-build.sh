#!/bin/sh
# Local ARM32 development build. Never upload ROM-derived objects.
set -eu
for name in ROOT OOT OUT TC RGDS_DEPS RGDS64_SOURCE; do
    eval 'value=$'"$name"
    [ -n "$value" ] || { echo "Set $name" >&2; exit 2; }
done
PORT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
export PORT
case "$OUT" in /*) ;; *) echo "OUT must be absolute" >&2; exit 2;; esac
[ "$OUT" != / ] && [ "$OUT" != "$ROOT" ] && [ "$OUT" != "$OOT" ] && [ "$OUT" != "$PORT" ] || exit 2
[ ! -L "$OUT" ] || exit 2
if [ -e "$OUT" ]; then
    [ -f "$OUT/.oot-zc-build" ] || { echo "Refusing to use existing non-ZC output" >&2; exit 2; }
else
    mkdir -p "$OUT"
    : > "$OUT/.oot-zc-build"
fi
pin=22f63210bf2efa105d97b7dbe571715afad348ae
actual=$(git -C "$RGDS64_SOURCE" rev-parse HEAD)
[ "$actual" = "$pin" ] || { echo "Expected RGDS64 $pin, got $actual" >&2; exit 2; }
git -C "$RGDS64_SOURCE" diff --quiet HEAD -- || { echo "Renderer checkout is modified" >&2; exit 2; }
export TARGET_RGDS=1 TARGET_RGDS_ZC=1 HOST32=0
if [ -n "${RGDS_ZC_SWAPMAP:-}" ]; then
    cp "$RGDS_ZC_SWAPMAP" "$OUT/oot_swapmap.bin"
    export SKIP_ASSETS=1
fi
sh "$PORT/tools/oot-build.sh"
[ -s "$OUT/oot_headless" ] && [ -s "$OUT/oot_swapmap.bin" ] || exit 1
[ ! -s "$OUT/compile_fail.txt" ] || { cat "$OUT/compile_fail.txt" >&2; exit 1; }
readelf -h "$OUT/oot_headless" | grep -Eq 'Machine:[[:space:]]+ARM[[:space:]]*$' || exit 1
if readelf -l "$OUT/oot_headless" | grep -q INTERP; then
    echo "Expected static ARM32 executable" >&2; exit 1
fi
cp "$OUT/oot_headless" "$OUT/oot-zc"
{
    printf 'game=%s\n' "$(git -C "$PORT" rev-parse HEAD)"
    printf 'renderer=%s\n' "$actual"
    printf 'decomp=%s\n' "$(git -C "$OOT" rev-parse HEAD)"
    (cd "$OUT" && sha256sum oot-zc oot_swapmap.bin)
} > "$OUT/zc-build-provenance.txt"
echo "Local experimental build: $OUT/oot-zc"
