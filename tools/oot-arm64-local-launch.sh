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
if [ -e zc-session.log ] || [ -L zc-session.log ]; then
    [ -f zc-session.log ] && [ ! -L zc-session.log ] || exit 2
    old=$(mktemp "$PWD/zc-session.previous.XXXXXX")
    mv zc-session.log "$old"
fi
set -C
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
export RGDS_NATIVE_DEPTH_BATCH="${RGDS_NATIVE_DEPTH_BATCH:-1}"
# The proven native audio helper remains separate from graphics.
if [ ! -r "${ALSA_CONFIG_PATH:-/nonexistent}" ] && [ -r /usr/share/alsa/alsa.conf ]; then
    export ALSA_CONFIG_PATH=/usr/share/alsa/alsa.conf ALSA_CONFIG_DIR=/usr/share/alsa
fi
export LD_LIBRARY_PATH="$root"
exec ./oot-zc --native-first-boot "$@" > "$PWD/zc-session.log" 2>&1
