#!/bin/sh
# Usage: sh tests/arm64-consumer-audit.sh CROSS_GCC CROSS_LD PATCHED_INCLUDES
set -eu
repo=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/link"
make_elf() {
    "$1" -std=gnu11 -D_POSIX_C_SOURCE=200809L -D_LANGUAGE_C -DF3DEX_GBI_2 -I"$3" -fno-pie -fno-builtin -c         -D"$4" "$repo/tests/arm64-consumer-audit.c" -o "$tmp/fixture.o"
    printf 'SECTIONS { .asset %s : { *(.data .data.* .rodata .rodata.*) } }\n' "$5" > "$tmp/fixture.ld"
    "$2" -T "$tmp/fixture.ld" "$tmp/fixture.o" -o "$tmp/link/$6.2.elf"
}
make_elf "$1" "$2" "$3" FIXTURE_LINK 0x06000000 object_link_child
make_elf "$1" "$2" "$3" FIXTURE_GOOD 0x04000000 gameplay_keep
python3 "$repo/tools/oot-arm64-consumer-audit.py" --objects-only "$tmp"
make_elf "$1" "$2" "$3" FIXTURE_BAD_JOINT 0x04000000 gameplay_keep
if python3 "$repo/tools/oot-arm64-consumer-audit.py" --objects-only "$tmp" >"$tmp/errors" 2>&1; then
    echo 'invalid animation was accepted' >&2
    exit 1
fi
grep -F 'SkelAnime_GetFrameData would read past frame data' "$tmp/errors"
(
    cd "$repo"
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tools python3 - <<'PY'
import runpy, struct
audit = runpy.run_path("tools/oot-arm64-consumer-audit.py")
s = audit["Segment"].__new__(audit["Segment"])
s.start = 0x03000000
s.blob = bytearray(128)
struct.pack_into("<B7xQ", s.blob, 0, 10, s.start + 32)
s.blob[16] = 20
struct.pack_into("<BB6xQQ", s.blob, 32, 2, 1, s.start + 56, s.start + 80)
struct.pack_into("<QQ", s.blob, 64, s.start + 80, 0)
assert audit["validate_room"](s, 2) == 1
try:
    audit["validate_room"](s, 0)
    raise AssertionError("cullable room accepted as normal")
except ValueError as e:
    assert "Room_Draw" in str(e)

s.start = 0x02000000
s.blob = bytearray(128)
struct.pack_into("<B7xQ", s.blob, 0, 13, s.start + 32)
s.blob[16] = 20
struct.pack_into("<B7xQ", s.blob, 32, 1, s.start + 64)
s.symbols = {"fixture_path": (s.start + 32, 16)}
assert audit["validate_scene"](s) == (1, 1)
print("Native scene stride, path points and room shape checks passed.")
PY
)
