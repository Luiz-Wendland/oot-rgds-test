#!/bin/sh
# Same-binary firmware A/B. Run on the RG DS Plus, not a PC.
# Usage: sh oot-bananaos-ab.sh PRIVATE_TEST_PACKAGE RESULTS_DIR
set -eu
umask 077
[ "$#" -eq 2 ] || { echo "usage: $0 PRIVATE_TEST_PACKAGE RESULTS_DIR" >&2; exit 2; }
src=$(CDPATH= cd -- "$1" && pwd -P)
mkdir -p "$2"
out=$(CDPATH= cd -- "$2" && pwd -P)
case "$out/" in "$src/"*) echo "Results must be outside the game package" >&2; exit 2;; esac
version=$(cat /etc/banana/version)
board=$(cat /etc/banana/board)
[ "$board" = rgds-plus ] || { echo "RG DS Plus required" >&2; exit 2; }
case "$version" in 0.5.3.6|0.6.0) ;; *) echo "Unsupported firmware: $version" >&2; exit 2;; esac
root="$out/$version"
[ ! -e "$root" ] || { echo "Results already exist: $root; choose a fresh RESULTS_DIR for another trial" >&2; exit 2; }
# Copy only the known local ARM64 stage files and configuration. Never
# touch the source, its saves, or its existing shader cache.
required="oot-zc oot64.cart librgds64-oot-local.so.1 rgds-audio-bridge rgds-panels.sh launch-zc.sh .rgds64-zc-session options.txt"
optional="native-provenance.json native-asset-report.json native-menu.cfg"
for f in $required; do
    [ -f "$src/$f" ] && [ ! -L "$src/$f" ] || { echo "Missing regular stage file: $f" >&2; exit 2; }
done
for f in $optional; do
    [ ! -L "$src/$f" ] || { echo "Refusing linked config: $f" >&2; exit 2; }
done
[ ! -e "$src/texturas_hd.pak" ] || { echo "Use the original textures, not an HD texture package" >&2; exit 2; }
grep -Eq '^[[:space:]]*max_resolution[[:space:]]*=[[:space:]]*320([[:space:]]|$)' "$src/options.txt" ||
    { echo "Set max_resolution=320 in the test package options first" >&2; exit 2; }
grep -Eq '^[[:space:]]*fixed_resolution[[:space:]]*=[[:space:]]*1([[:space:]]|$)' "$src/options.txt" ||
    { echo "Set fixed_resolution=1 in the test package options first" >&2; exit 2; }
grep -Eq '^[[:space:]]*retro_filter[[:space:]]*=[[:space:]]*0([[:space:]]|$)' "$src/options.txt" ||
    { echo "Set retro_filter=0 in the test package options first" >&2; exit 2; }
mkdir "$root"
mkdir "$root/mesa-cache"
printf '%s\n' "$version" > "$root/firmware.txt"
printf '%s\n' "$board" > "$root/board.txt"
uname -a > "$root/kernel.txt"
cp /etc/os-release "$root/os-release.txt"
(
    cd "$src"
    sha256sum $required
    for f in $optional; do
        if [ -f "$f" ]; then sha256sum "$f"; fi
    done
) > "$root/inputs.sha256"
# Old and new OS can report the same Mesa version; retain actual mapped
# library paths and hashes. Driver switching is NOT performed here.
(dmesg 2>/dev/null | grep -Ei 'panfrost|mali|tiler:' || :) > "$root/kernel-gpu.txt"
snapshot() {
    for p in /sys/class/thermal/thermal_zone*/type /sys/class/thermal/thermal_zone*/temp \
        /sys/devices/system/cpu/cpufreq/policy*/scaling_governor \
        /sys/devices/system/cpu/cpufreq/policy*/scaling_cur_freq /sys/devices/system/cpu/cpufreq/policy*/scaling_max_freq \
        /sys/class/devfreq/*/cur_freq /sys/class/devfreq/*/governor; do
        if [ -r "$p" ]; then printf '%s=' "$p"; cat "$p"; fi
    done
}
run() {
    label=$1 target=$2 seconds=$3
    dest="$root/$label"
    mkdir "$dest"
    work=$(mktemp -d "$root/.work.XXXXXX")
    for f in $required $optional; do
        if [ -f "$src/$f" ]; then cp -p "$src/$f" "$work/$f"; fi
    done
    (cd "$work" && sha256sum -c "$root/inputs.sha256") > "$dest/inputs-check.txt"
    mkdir "$work/saves-zc"
    snapshot > "$dest/before.txt"
    printf 'target=%s\nseconds=%s\nwarp=0xEE\nprofile=replay\n' "$target" "$seconds" > "$dest/settings.txt"
    echo "$version $label: $target FPS target ($seconds s)"
    (
        cd "$work"
        # Remove inherited graphics overrides, then let the pinned launcher
        # select its usual SDL/EGL, CPU profile, panel ownership and audio.
        for name in $(env | sed -n 's/^\([A-Za-z_][A-Za-z0-9_]*\)=.*/\1/p' |
            grep -E '^(RGDS_|RG64_|SDL_|MESA_|LIBGL_|PAN_MESA_|GALLIUM_|GBM_|EGL_|LD_)' || :); do
            unset "$name"
        done
        export RGDS_NATIVE_OPT_PROFILE=replay RGDS_NATIVE_DOBRA=1 RGDS_NATIVE_FI=1
        export RGDS_NATIVE_FPS="$target" RGDS_NATIVE_HUD=1 RGDS_NATIVE_HUD_LOG=1
        export RGDS_NATIVE_FRAME_LOG=1 RGDS_NATIVE_CPU_PROFILE=performance
        export RGDS_NATIVE_PANFROST_PROFILE=1 RG64_RENDERER_METRICS=0 RG64_GPU_TIMERS=0
        export RGDS_NATIVE_DEPTH_CALLBACK_BATCH=0 RG64_ZC_DECAL_TOLERANCE=resident
        export MESA_SHADER_CACHE_DIR="$root/mesa-cache" RGDS_NATIVE_SHADER_CACHE=1
        exec sh ./launch-zc.sh --warp 0xEE --seconds "$seconds"
    ) > "$dest/launcher.log" 2>&1 &
    pid=$!
    sleep 8
    if [ -r "/proc/$pid/maps" ]; then
        awk '$6 ~ /\/(libEGL|libGLES|libSDL|libgallium|panfrost_dri|libgbm|libdrm|libasound|libmali)/ {print $6}' \
            "/proc/$pid/maps" | sort -u > "$dest/runtime-libs.txt"
    else
        : > "$dest/runtime-libs.txt"
    fi
    rc=0
    wait "$pid" || rc=$?
    printf '%s\n' "$rc" > "$dest/exit-code.txt"
    if [ -f "$work/zc-session.log" ]; then cp "$work/zc-session.log" "$dest/session.log"; fi
    snapshot > "$dest/after.txt"
    : > "$dest/runtime-libs.sha256"
    while IFS= read -r p; do
        if [ -f "$p" ]; then sha256sum "$p" >> "$dest/runtime-libs.sha256"; fi
    done < "$dest/runtime-libs.txt"
    if [ "$rc" -ne 0 ] || [ ! -s "$dest/session.log" ] || [ ! -s "$dest/runtime-libs.txt" ]; then
        echo "Incomplete run; retained private work directory $work and logs in $dest" >&2
        exit 1
    fi
    # Only the fresh directory created above, never the source.
    rm -rf -- "$work"
}
# Warm the driver-keyed cache once for each target. Not measured.
run warmup-20 20 15
run warmup-60 60 15
# Interleave targets to reduce thermal/order bias within each firmware.
for i in 1 2 3; do
    if [ "$i" -eq 2 ]; then
        run "r$i-20" 20 45
        run "r$i-60" 60 45
    else
        run "r$i-60" 60 45
        run "r$i-20" 20 45
    fi
done
echo "Completed $version. Keep this evidence private; run the same script and source package on the other OS."
