#!/bin/sh
# Stage a NEW local test directory; never modify an existing installation.
set -eu
[ "$#" -eq 4 ] || { echo "Usage: $0 BUILD_DIR ARM64_WORKER ARM64_AUDIO_OR_DASH NEW_ZeldaOoT-ZC-NAME_DIR" >&2; exit 2; }
build=$1 worker=$2 audio=$3 dest=$4
case "$(basename "$dest")" in ZeldaOoT-ZC-?*) ;; *) echo "Use a new ZeldaOoT-ZC-* directory" >&2; exit 2;; esac
[ -f "$build/.oot-zc-build" ] && [ -s "$build/zc-build-provenance.txt" ] || exit 2
[ -x "$build/oot-zc" ] && [ -s "$build/oot_swapmap.bin" ] && [ -x "$worker" ] || exit 2
# Revalidate both game-side inputs against the successful private build
# before staging. Never accept hashes from a failed or stale build.
for name in oot-zc oot_swapmap.bin; do
    expected=$(awk -v n="$name" '$2==n {print $1}' "$build/zc-build-provenance.txt")
    actual=$(sha256sum "$build/$name" | cut -d' ' -f1)
    [ -n "$expected" ] && [ "$actual" = "$expected" ] || {
        echo "Private build checksum mismatch: $name" >&2; exit 2;
    }
done
readelf -h "$build/oot-zc" | grep -Eq 'Machine:[[:space:]]+ARM[[:space:]]*$' || exit 2
readelf -h "$worker" | grep -q AArch64 || exit 2
renderer=$(sed -n 's/^renderer=//p' "$build/zc-build-provenance.txt")
worker_dir=$(CDPATH= cd -- "$(dirname "$worker")" && pwd)
[ -s "$worker_dir/renderer-commit.txt" ] && [ "$(cat "$worker_dir/renderer-commit.txt")" = "$renderer" ] || {
    echo "Worker must come from the matching renderer artifact" >&2; exit 2;
}
expected=$(awk '$2=="rgds64-oot-zc"{print $1}' "$worker_dir/SHA256SUMS")
actual=$(sha256sum "$worker" | cut -d' ' -f1)
[ -n "$expected" ] && [ "$actual" = "$expected" ] || {
    echo "Worker checksum mismatch" >&2; exit 2;
}
if [ "$audio" != "-" ]; then
    [ -x "$audio" ] && readelf -h "$audio" | grep -q AArch64 || exit 2
fi
mkdir "$dest"
cp "$build/oot-zc" "$build/oot_swapmap.bin" "$build/zc-build-provenance.txt" "$dest/"
cp "$worker" "$dest/rgds64-oot-zc"
cp "$worker_dir/renderer-commit.txt" "$dest/"
if [ -s "$build/zc-shared-layout.txt" ]; then cp "$build/zc-shared-layout.txt" "$dest/"; fi
if [ "$audio" != "-" ]; then cp "$audio" "$dest/rgds-audio-bridge"; fi
mkdir "$dest/saves-zc"
printf 'RGDS64-ZC-EXPERIMENT-1\n' > "$dest/.rgds64-zc-session"
cat > "$dest/launch-zc.sh" <<'LAUNCH'
#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")"
# Keep the last failed/flickering run available after another launch.
# Rotate by rename; never truncate a pre-existing file or follow symlinks.
if [ -e zc-session.log ] || [ -L zc-session.log ]; then
    [ -f zc-session.log ] && [ ! -L zc-session.log ] || exit 2
    old=$(mktemp "$PWD/zc-session.previous.XXXXXX")
    mv zc-session.log "$old"
fi
set -C
unset EGL_PLATFORM LIBGL_ALWAYS_SOFTWARE RGDS_ZC_HEADLESS
export SDL_VIDEODRIVER=offscreen SDL_BANANA_PANELS=stack
export RG64_ZC_WINDOW_WIDTH=1024 RG64_ZC_WINDOW_HEIGHT=1536
export RG64_ZC_TOP_WIDTH=1024 RG64_ZC_TOP_HEIGHT=768
export RGDS_ZC_WORKER="$PWD/rgds64-oot-zc"
# Never inherit a build-host ALSA path. The helper uses the native device
# configuration. Keep a readable explicit override supplied by the caller.
if [ ! -r "${ALSA_CONFIG_PATH:-/nonexistent}" ] && [ -r /usr/share/alsa/alsa.conf ]; then
    export ALSA_CONFIG_PATH=/usr/share/alsa/alsa.conf
    export ALSA_CONFIG_DIR=/usr/share/alsa
fi
export RG64_ZC_PROFILE="${RG64_ZC_PROFILE:-1}"
export RG64_ZC_TRACE="${RG64_ZC_TRACE:-1}"
# Diagnostic HUD occupies only the lower panel in the same GLES context.
export RG64_ZC_OVERLAY="${RG64_ZC_OVERLAY:-1}"
export RG64_ZC_PANFROST_PROFILE="${RG64_ZC_PANFROST_PROFILE:-$RG64_ZC_OVERLAY}"
# FPS target is persisted in options.txt; F+START opens the GPU menu.
# Single-task private diagnostic, never enabled by default.
if [ -n "${RGDS_ZC_FI_TASK:-}" ]; then
    export RGDS_ZC_FI_DIR="$(mktemp -d /tmp/rgds64-fi.XXXXXX)"
    printf 'Private FI diagnostic directory: %s\n' "$RGDS_ZC_FI_DIR" >&2
fi
export RG64_ZC_SWAP_INTERVAL="${RG64_ZC_SWAP_INTERVAL:-0}"
export RGDS_ZC_DEPTH_BATCH="${RGDS_ZC_DEPTH_BATCH:-1}"
# SDL_BANANA_READBACK is presence-based. Do not set it to "0".
if [ "${RG64_ZC_BANANA_TRACE:-0}" = 1 ]; then export SDL_BANANA_TRACE=1; fi
if [ "${RG64_ZC_CAPTURE:-0}" = 1 ] && [ -z "${RG64_ZC_CAPTURE_DIR:-}" ]; then
    export RG64_ZC_CAPTURE_DIR="$(mktemp -d /tmp/rgds64-capture.XXXXXX)"
    printf 'Private capture directory: %s\n' "$RG64_ZC_CAPTURE_DIR" >&2
fi
# Optional experimental optimization; first boot retains known layout
# behavior unless explicitly enabled for a separate session.
export RGDS_ZC_SHARE_STATICS="${RGDS_ZC_SHARE_STATICS:-0}"
exec ./oot-zc "$@" > "$PWD/zc-session.log" 2>&1
LAUNCH
chmod +x "$dest/launch-zc.sh"
(cd "$dest" && sha256sum oot-zc oot_swapmap.bin rgds64-oot-zc > zc-binaries.sha256)
echo "Staged $dest. Provide an independent valid local ROM/cart; use official Ports launcher."
