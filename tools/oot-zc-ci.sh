#!/bin/sh
# ROM-free ARMHF source and static-link gate. Never makes a playable ROM port.
set -eu
: "${OOT:?Public pinned decomp checkout}"
: "${RGDS64_SOURCE:?Public pinned renderer checkout}"
: "${OUT:?Fresh CI output}"
: "${RGDS_DEPS:?ARMHF header/archive prefix}"
PORT=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
ROOT="$OUT"
CC=arm-linux-gnueabihf-gcc
NM=arm-linux-gnueabihf-nm
mkdir -p "$OUT" "$OUT/obj3" "$OUT/log3" "$OUT/platform_obj" "$OUT/reports"
TREE="$OUT/tree"
OBJ="$OUT/obj3"
LOG="$OUT/log3"
if ! python3 "$PORT/tools/oot-patch.py" "$OOT" "$TREE" > "$OUT/reports/patch.log" 2>&1 ||
   ! python3 "$PORT/tools/oot-zc-patch.py" "$OOT" "$TREE" >> "$OUT/reports/patch.log" 2>&1; then
    tail -n 100 "$OUT/reports/patch.log" >&2
    exit 1
fi
: > "$OUT/reports/compile-fail.txt"
# Use the same source-level flags as the local ARM build. This distro
# cross-compiler is allowed here ONLY for ROM-free compile diagnostics.
cat > "$OUT/ci-cc" <<'EOF'
#!/bin/sh
exec arm-linux-gnueabihf-gcc "$@"
EOF
chmod +x "$OUT/ci-cc"
python3 "$PORT/tools/oot-zc-ci-kaleido.py" "$TREE" | tee "$OUT/reports/portrait-probe.txt"
for src in src/code/PreRender.c src/code/z_play.c src/code/z_player_lib.c src/code/z_room.c src/code/zc_ci_lights_probe.c src/overlays/misc/ovl_kaleido_scope/zc_ci_kaleido_probe.c; do
    CC="$OUT/ci-cc" NM="$NM" ROOT="$ROOT" OOT="$OOT" PORT="$PORT" OUT="$OUT" TREE="$TREE" OBJ="$OBJ" LOG="$LOG" \
      HOST32=0 TARGET_RGDS=1 TARGET_RGDS_ZC=1 RGDS64_SOURCE="$RGDS64_SOURCE" \
      sh "$PORT/tools/oot-build.sh" --one "$src" >> "$OUT/reports/compile-fail.txt" 2>&1
    name=$(echo "$src" | tr '/' '_' | sed 's/\.c$/.o/')
    [ -s "$OBJ/$name" ] || printf 'FAIL %s\n' "$src" >> "$OUT/reports/compile-fail.txt"
done
for src in "$PORT"/platform/*.c "$PORT"/port/*.c "$PORT"/port/gfx/*.c "$PORT"/port/audio/*.c \
           "$PORT"/port/miyoo/*.c "$PORT"/port/rgds/*.c "$RGDS64_SOURCE"/adapters/oot/zc_client.c; do
    name=$(basename "$src" .c)
    "$CC" -c "$src" -o "$OUT/platform_obj/$name.o" -std=gnu99 -O2 -g1 -Wall -ffp-contract=off \
        -D_LANGUAGE_C -DF3DEX_GBI_2 -DTARGET_MIYOO -DTARGET_RGDS -DTARGET_RGDS_ZC \
        -marm -mcpu=cortex-a7 -mfpu=neon-vfpv4 -mfloat-abi=hard \
        -I"$RGDS_DEPS/include" -I"$RGDS_DEPS/include/libdrm" -I"$RGDS64_SOURCE/include" \
        -I"$PORT/platform" -I"$PORT/port" -idirafter "$OOT/include" \
        > "$LOG/platform_$name.txt" 2>&1 || printf 'FAIL %s\n' "$name" >> "$OUT/reports/compile-fail.txt"
done
# Compile and run the same portable exporter fixture on the host.
cc -std=c11 -O2 -Wall -Wextra -DTARGET_RGDS_ZC -I"$PORT/port" -I"$RGDS64_SOURCE/include" "$PORT/tests/fi-export.c" "$PORT/port/rgds/fi_export.c" -o "$OUT/fi-export-test"
"$OUT/fi-export-test" > "$OUT/reports/fi-export.txt"
cc -std=c11 -O2 -Wall -Wextra -I"$PORT/port" -I"$RGDS64_SOURCE/include" "$PORT/tests/zc-menu.c" -o "$OUT/zc-menu-test"
"$OUT/zc-menu-test" > "$OUT/reports/zc-menu.txt"
# All source failures are collected before the build exits.
cp "$LOG"/*.txt "$OUT/reports/"
cat "$OUT/reports/compile-fail.txt"
if [ -s "$OUT/reports/compile-fail.txt" ]; then
    # Surface real diagnostics directly in the run, not just the list of
    # failed units. Keep the full logs in the existing ROM-free artifact.
    for logfile in "$LOG"/*.txt; do
        if grep -Eq '(^|[ :])((fatal )?error:|undefined reference)' "$logfile"; then
            printf '\n--- %s ---\n' "$(basename "$logfile")"
            tail -n 80 "$logfile"
        fi
    done
    exit 1
fi
arm-linux-gnueabihf-ld -r -o "$OUT/oot-zc-platform.o" "$OUT/platform_obj"/*.o "$OBJ"/*.o \
    > "$OUT/reports/partial-link.log" 2>&1
readelf -h "$OUT/oot-zc-platform.o" > "$OUT/reports/platform-elf.txt"
grep -Eq 'Machine:[[:space:]]+ARM[[:space:]]*$' "$OUT/reports/platform-elf.txt"
# The partial link intentionally leaves the rest of the actual game symbols
# unresolved. Never label it a runnable Zelda executable.
cat > "$OUT/layout-probe.c" <<'EOF'
#define _GNU_SOURCE
#include <sys/mman.h>
#include <xf86drm.h>
#include <xf86drmMode.h>
#include <alsa/asoundlib.h>
volatile unsigned demo_data __attribute__((section("game_data"))) = 42;
volatile unsigned demo_bss __attribute__((section("game_bss")));
int main(void) {
    snd_pcm_t *pcm = 0;
    int fd = memfd_create("zc-ci", MFD_CLOEXEC);
    drmModeRes *res = drmModeGetResources(fd);
    if (res) drmModeFreeResources(res);
    return snd_pcm_open(&pcm, "default", SND_PCM_STREAM_PLAYBACK, 0) + demo_data + demo_bss;
}
EOF
"$CC" -static -no-pie -marm -mcpu=cortex-a7 -mfpu=neon-vfpv4 -mfloat-abi=hard \
    -I"$RGDS_DEPS/include" -I"$RGDS_DEPS/include/libdrm" \
    -Wl,-Ttext-segment=0x80400000 -Wl,-T,"$PORT/tools/oot-zc-sections.ld" \
    "$OUT/layout-probe.c" -L"$RGDS_DEPS/lib" -ldrm -lasound -ldl -lrt -lm -lpthread \
    -o "$OUT/layout-probe" > "$OUT/reports/static-link.log" 2>&1
python3 "$PORT/tools/oot-zc-layout.py" "$OUT/layout-probe" | tee "$OUT/reports/shared-layout.txt"
readelf -h -lW "$OUT/layout-probe" > "$OUT/reports/static-elf.txt"
printf 'ROM-free ARMHF source/partial-link/layout gate passed. Not a full game build.\n' > "$OUT/reports/result.txt"
