#!/bin/sh
# No private ROM, generated assets, GLES, or donor checkout required.
set -eu
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT HUP INT TERM
for profile in TARGET_RGDS_ZC TARGET_RGDS_LOCAL; do
    "${CC:-cc}" -std=gnu99 -O2 -UNDEBUG -D"$profile" -ffunction-sections -fdata-sections -Wl,--gc-sections \
        "$root/tests/native-legacy-state-guard.c" "$root/port/savestate.c" -pthread -o "$tmp/guard"
    "$tmp/guard"
done
