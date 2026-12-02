#!/bin/sh
# Stage a NEW local test directory; never modify an existing installation.
set -eu
[ "$#" -eq 4 ] || { echo "Usage: $0 BUILD_DIR ARM64_WORKER ARM64_AUDIO_OR_DASH NEW_ZeldaOoT-ZC-NAME_DIR" >&2; exit 2; }
build=$1 worker=$2 audio=$3 dest=$4
case "$(basename "$dest")" in ZeldaOoT-ZC-?*) ;; *) echo "Use a new ZeldaOoT-ZC-* directory" >&2; exit 2;; esac
[ -f "$build/.oot-zc-build" ] && [ -s "$build/zc-build-provenance.txt" ] || exit 2
[ -x "$build/oot-zc" ] && [ -s "$build/oot_swapmap.bin" ] && [ -x "$worker" ] || exit 2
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
if [ "$audio" != "-" ]; then cp "$audio" "$dest/rgds-audio-bridge"; fi
mkdir "$dest/saves-zc"
printf 'RGDS64-ZC-EXPERIMENT-1\n' > "$dest/.rgds64-zc-session"
cat > "$dest/launch-zc.sh" <<'LAUNCH'
#!/bin/sh
set -eu
cd "$(dirname "$0")"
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
# Optional experimental optimization; first boot retains known layout
# behavior unless explicitly enabled for a separate session.
export RGDS_ZC_SHARE_STATICS="${RGDS_ZC_SHARE_STATICS:-0}"
exec ./oot-zc "$@" > "$PWD/zc-session.log" 2>&1
LAUNCH
chmod +x "$dest/launch-zc.sh"
(cd "$dest" && sha256sum oot-zc oot_swapmap.bin rgds64-oot-zc > zc-binaries.sha256)
echo "Staged $dest. Provide an independent valid local ROM/cart; use official Ports launcher."
