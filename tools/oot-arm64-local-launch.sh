#!/bin/sh
# Private local ARM64 renderer profile. No worker is installed or invoked.
set -eu
umask 077
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$root"
if [ ! -x ./oot-zc ] || [ ! -f ./librgds64-oot-local.so.1 ]; then
    echo "Missing local ARM64 game or renderer library." >&2
    exit 1
fi
unset EGL_PLATFORM LIBGL_ALWAYS_SOFTWARE RGDS_NATIVE_HEADLESS RGDS_ZC_HEADLESS RGDS_ZC_WORKER
unset RGDS_ZC_FI_TASK RGDS_ZC_FI_DIR RG64_ZC_CAPTURE RG64_ZC_CAPTURE_DIR
unset LD_PRELOAD LD_AUDIT
# Same release SDL video ownership and panel handoff as the SM64 launcher.
export SDL_VIDEODRIVER=offscreen SDL_BANANA_PANELS=stack
export RGDS_NATIVE_WIDTH=1024 RGDS_NATIVE_HEIGHT=1536
export RGDS_NATIVE_TOP_WIDTH=1024 RGDS_NATIVE_TOP_HEIGHT=768
export RGDS_MENU_PANEL="${RGDS_MENU_PANEL:-bottom}"
if [ "$RGDS_MENU_PANEL" != top ]; then
    if [ -r ./rgds-panels.sh ]; then
        . ./rgds-panels.sh
        rgds_restore_companion_panel /run/banana/panel-off /sys/class/backlight ||
            export RGDS_MENU_PANEL=top
    else
        export RGDS_MENU_PANEL=top
    fi
fi
unset RGDS_ZC_SHARE_STATICS RG64_ZC_DISABLE_FI
export RGDS_NATIVE_SWAP_INTERVAL="${RGDS_NATIVE_SWAP_INTERVAL:-0}"
export RGDS_NATIVE_PACE="${RGDS_NATIVE_PACE:-0}"
# Combined experiment: Dobra owns composition; FI is independently
# selectable. The menu still chooses 20/30/60 during the session.
export RGDS_NATIVE_DOBRA="${RGDS_NATIVE_DOBRA:-1}"
export RGDS_NATIVE_FI="${RGDS_NATIVE_FI:-1}"
# Explicit diagnostic target, independent of stale 20 FPS settings.
# Set RGDS_NATIVE_FPS=20 or 30 for A/B; 0 restores saved preference.
export RGDS_NATIVE_FPS="${RGDS_NATIVE_FPS:-60}"
# Compact native HUD; auto honors the saved preference. Profiling is used
# only when real device-wide GPU load is unavailable and the HUD is visible.
export RGDS_NATIVE_HUD="${RGDS_NATIVE_HUD:-1}"
export RGDS_NATIVE_PANFROST_PROFILE="${RGDS_NATIVE_PANFROST_PROFILE:-1}"
export RGDS_NATIVE_HUD_LOG="${RGDS_NATIVE_HUD_LOG:-1}"
export RGDS_NATIVE_FI_DELIVERY="${RGDS_NATIVE_FI_DELIVERY:-1}"
export RG64_ZC_DECAL_TOLERANCE="${RG64_ZC_DECAL_TOLERANCE:-resident}"
export RGDS_NATIVE_DEPTH_BATCH="${RGDS_NATIVE_DEPTH_BATCH:-1}"
# Exact sun+point-light callback batch; keep the proven Replay as control.
export RGDS_NATIVE_DEPTH_CALLBACK_BATCH="${RGDS_NATIVE_DEPTH_CALLBACK_BATCH:-0}"
echo "[rgds-depth-callback] combined=$RGDS_NATIVE_DEPTH_CALLBACK_BATCH" >&2
# Exact cache candidates; region mode can be disabled separately for A/B.
export RG64_OOT_DEPTH_TILE_CACHE="${RG64_OOT_DEPTH_TILE_CACHE:-1}"
# Prior candidate passed its two-architecture synthetic suite.
# Replay adds deeper task-local compilation and geometry residency.
export RGDS_NATIVE_OPT_PROFILE="${RGDS_NATIVE_OPT_PROFILE:-replay}"
case "$RGDS_NATIVE_OPT_PROFILE" in
    baseline) opt=0; replay=0 ;;
    candidate) opt=1; replay=0 ;;
    replay) opt=1; replay=1 ;;
    *) echo "Unknown RGDS_NATIVE_OPT_PROFILE" >&2; exit 2 ;;
esac
export RG64_OOT_DEPTH_REGION_CACHE="${RG64_OOT_DEPTH_REGION_CACHE:-$opt}"
export RG64_OOT_DEPTH_REGION_MIN="${RG64_OOT_DEPTH_REGION_MIN:-3}"
export RG64_OOT_TEXTURE_INDEX="${RG64_OOT_TEXTURE_INDEX:-1}"
export RG64_OOT_TEXTURE_REUSE="${RG64_OOT_TEXTURE_REUSE:-$opt}"
export RG64_TEXTURE_BATCH_SAFE="${RG64_TEXTURE_BATCH_SAFE:-$opt}"
export RG64_SHADER_CANONICAL="${RG64_SHADER_CANONICAL:-$opt}"
export RG64_BATCH_CANONICAL="${RG64_BATCH_CANONICAL:-$opt}"
export RG64_OOT_TEXTURE_MASK="${RG64_OOT_TEXTURE_MASK:-$opt}"
export RG64_DECAL_REGION="${RG64_DECAL_REGION:-$opt}"
export RG64_OOT_MATERIAL_RUNS="${RG64_OOT_MATERIAL_RUNS:-$opt}"
export RG64_OOT_VERTEX_MEMO="${RG64_OOT_VERTEX_MEMO:-$opt}"
export RGDS_NATIVE_FI_DIRECT_SLOT="${RGDS_NATIVE_FI_DIRECT_SLOT:-$opt}"
export RG64_OOT_COMMAND_BLOCKS="${RG64_OOT_COMMAND_BLOCKS:-$replay}"
export RG64_OOT_PROJECTED_MEMO="${RG64_OOT_PROJECTED_MEMO:-$replay}"
export RG64_VERTEX_RESIDENT="${RG64_VERTEX_RESIDENT:-$replay}"
export RGDS_NATIVE_FI_PHASE_LOCK="${RGDS_NATIVE_FI_PHASE_LOCK:-1}"
export RGDS_NATIVE_FI_PAIR="${RGDS_NATIVE_FI_PAIR:-1}"
export RGDS_NATIVE_FI_PACK_LIVE="${RGDS_NATIVE_FI_PACK_LIVE:-1}"
export RGDS_NATIVE_FRAME_LOG="${RGDS_NATIVE_FRAME_LOG:-1}"
export RG64_RENDERER_METRICS="${RG64_RENDERER_METRICS:-0}"
# Use Mesa's own driver-keyed on-disk cache, not serialized GL objects.
# Respect firmware/user settings and never block game startup on cache I/O.
if [ "${RGDS_NATIVE_SHADER_CACHE:-$opt}" = 1 ] && [ "${MESA_SHADER_CACHE_DISABLE:-false}" != true ]; then
    if [ -z "${MESA_SHADER_CACHE_DIR:-}" ]; then
        if mkdir -p "$root/mesa-cache" 2>/dev/null && [ -w "$root/mesa-cache" ]; then
            export MESA_SHADER_CACHE_DIR="$root/mesa-cache"
        else
            echo "[rgds-shader-cache] private directory unavailable; Mesa default retained" >&2
        fi
    fi
    export MESA_SHADER_CACHE_MAX_SIZE="${MESA_SHADER_CACHE_MAX_SIZE:-64M}"
    if [ "${RGDS_NATIVE_SHADER_CACHE_STATS:-0}" = 1 ]; then
        export MESA_SHADER_CACHE_SHOW_STATS=true
    fi
fi
echo "[rgds-preflight] opt_profile=$RGDS_NATIVE_OPT_PROFILE depth_region=$RG64_OOT_DEPTH_REGION_CACHE region_min=$RG64_OOT_DEPTH_REGION_MIN texture_reuse=$RG64_OOT_TEXTURE_REUSE decal_region=$RG64_DECAL_REGION material_runs=$RG64_OOT_MATERIAL_RUNS vertex_memo=$RG64_OOT_VERTEX_MEMO fi_direct_slot=$RGDS_NATIVE_FI_DIRECT_SLOT command_blocks=$RG64_OOT_COMMAND_BLOCKS projected_memo=$RG64_OOT_PROJECTED_MEMO vertex_resident=$RG64_VERTEX_RESIDENT" >&2
export RGDS_NATIVE_CPU_PROFILE="${RGDS_NATIVE_CPU_PROFILE:-performance}"
# The proven native audio helper remains separate from graphics.
if [ ! -r "${ALSA_CONFIG_PATH:-/nonexistent}" ] && [ -r /usr/share/alsa/alsa.conf ]; then
    export ALSA_CONFIG_PATH=/usr/share/alsa/alsa.conf ALSA_CONFIG_DIR=/usr/share/alsa
fi
export LD_LIBRARY_PATH="$root"
# Only the child that has acquired the play lock may rotate this log.
export RGDS_NATIVE_SESSION_LOG=1
exec ./oot-zc --native-first-boot "$@"
