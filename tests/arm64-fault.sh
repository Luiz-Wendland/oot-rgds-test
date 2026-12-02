#!/bin/sh
# Native signal fixture, plus the same AArch64 fixture when requested; no ROM.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT HUP INT TERM
# Each execution has a hard deadline so a broken crash handler can't hang tests.
compile() {
    cc="$1"
    shift
    "$cc" -std=gnu11 -O2 -Wall -Wextra -Werror -g -pthread -I"$root/port" \
        "$root/port/arm64_fault.c" "$root/tests/arm64-fault.c" "$@"
}
compile "${CC:-cc}" -DOOT_ARM64_FAULT_HOST_TEST -o "$work/fault-host"
timeout 10 "$work/fault-host"
if [ -n "${AARCH64_CC:-}" ]; then
    compile "$AARCH64_CC" -static -o "$work/fault-aarch64"
    readelf -h "$work/fault-aarch64" | grep -q 'Machine:.*AArch64'
    if [ -n "${AARCH64_RUNNER:-}" ]; then
        timeout 10 "$AARCH64_RUNNER" "$work/fault-aarch64"
    elif [ "$(uname -m)" = aarch64 ]; then
        timeout 10 "$work/fault-aarch64"
    else
        echo 'AArch64 fixture linked; not run (set AARCH64_RUNNER to qemu-aarch64 to run it).'
    fi
fi
