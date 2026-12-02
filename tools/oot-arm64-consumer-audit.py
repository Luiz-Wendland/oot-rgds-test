#!/usr/bin/env python3
"""Audit first-boot skeleton and animation records in existing private pass-2 ELFs.

No ROM, new link, rebuild, review waiver, or executable output. This checks
the CPU-side LP64 graph that the game traverses, not display-list execution.
"""
import argparse
from pathlib import Path
import struct
import sys

from elfmini import Elf


class Segment:
    def __init__(self, path, expected_segment):
        elf = Elf(path)
        if elf.bits != 64 or elf.e != "<" or struct.unpack_from("<HH", elf.data, 16) != (2, 183):
            raise ValueError(f"{path.name}: expected linked AArch64 ELF")
        sec, = [s for s in elf.sections if s.name == ".asset"]
        if sec.addr >> 24 != expected_segment or (sec.addr & 0xffffff) + sec.size > 0x1000000:
            raise ValueError(f"{path.name}: invalid segmented .asset range")
        self.start, self.blob = sec.addr, elf.section_bytes(sec)
        self.symbols = {}
        for name, addr, size, kind, binding, section in elf.symbols():
            if kind == 1 and size and section == sec.idx:
                if name in self.symbols:
                    raise ValueError(f"ambiguous asset symbol: {name}")
                self.read(addr, size)
                self.symbols[name] = (addr, size)

    def read(self, addr, size, align=1):
        offset = addr - self.start
        if size <= 0 or offset < 0 or offset + size > len(self.blob) or addr % align:
            raise ValueError("pointer/extent outside the loaded segment or misaligned")
        return self.blob[offset:offset + size]

    def symbol(self, name, size=None, align=1):
        if name not in self.symbols:
            raise ValueError(f"missing asset symbol: {name}")
        addr, actual = self.symbols[name]
        if size is not None and actual != size:
            raise ValueError(f"{name}: expected {size} LP64 bytes, got {actual}")
        return addr, self.read(addr, actual, align)


def validate_skeleton(seg, header, limbs, flex):
    # SkelAnime_Init/InitLink dereference one native pointer in the header;
    # DrawFlexLod/DrawOpa index a void** table, then a LodLimb/StandardLimb.
    _, record = seg.symbol(header, 24 if flex else 16, 8)
    ptr, count = struct.unpack_from("<QB", record)
    if count == 0 or count == 255 or (flex and record[16] > count):
        raise ValueError(f"{header}: invalid limb/display-list count")
    addr, table = seg.symbol(limbs, count * 8, 8)
    if ptr != addr:
        raise ValueError(f"{header}: skeleton table pointer does not resolve to {limbs}")
    limb_pointers = struct.unpack(f"<{count}Q", table)
    if len(set(limb_pointers)) != count:
        raise ValueError(f"{header}: repeated limb pointer")
    expected_width = 24 if flex else 16
    # Limb pointers must land on exact record starts, not old offsets inside
    # otherwise in-bounds data. Use the linked STT_OBJECT sizes as evidence.
    valid_limb_starts = {addr for addr, size in seg.symbols.values() if size == expected_width}
    edges = []
    for idx, limb in enumerate(limb_pointers):
        if limb not in valid_limb_starts:
            raise ValueError(f"{limbs}[{idx}]: not a native limb record")
        data = seg.read(limb, expected_width, 8)
        indices = (data[6], data[7])
        if any(edge != 0xff and edge >= count for edge in indices):
            raise ValueError(f"{limbs}[{idx}]: invalid child or sibling index")
        edges.append(indices)
        for dl in struct.unpack_from("<QQ" if flex else "<Q", data, 8):
            if dl:
                seg.read(dl, 8, 8)
    checked = set()

    def walk(idx, path):
        if idx == 0xff:
            return
        if idx in path:
            raise ValueError(f"{header}: cycle in child/sibling traversal")
        if idx in checked:
            return
        for child in edges[idx]:
            walk(child, path | {idx})
        checked.add(idx)

    walk(0, set())
    return count


def validate_fairy_animation(seg, joints):
    # SkelAnime_GetFrameData indexes three halfwords per joint. For a dynamic
    # index it adds frame to the base index before reading a signed halfword.
    _, data = seg.symbol("gFairyAnim", 32, 8)
    frames, frame_ptr, joint_ptr, static_max = struct.unpack("<h6xQQH6x", data)
    frame_addr, frame_data = seg.symbol("gFairyFrameData", align=2)
    joint_addr, joint_data = seg.symbol("gFairyJointIndices", align=2)
    if frame_ptr != frame_addr or joint_ptr != joint_addr:
        raise ValueError("gFairyAnim: frame or joint pointer does not resolve")
    if frames <= 0 or len(frame_data) % 2 or len(joint_data) != joints * 6 or static_max > len(frame_data) // 2:
        raise ValueError("gFairyAnim: incompatible frame or joint extent")
    for index, in struct.iter_unpack("<H", joint_data):
        if index + (frames - 1 if index >= static_max else 0) >= len(frame_data) // 2:
            raise ValueError("gFairyAnim: SkelAnime_GetFrameData would read past frame data")
    return frames


def commands(seg, start):
    # Scene_ExecuteCommands advances SceneCmd* (16-byte native union).
    for i in range(64):
        record = seg.read(start + i * 16, 16, 8)
        code, payload = struct.unpack("<B7xQ", record)
        if code >= 0x1a:
            raise ValueError("invalid native scene command opcode")
        if code == 0x14:
            return
        yield code, payload
    raise ValueError("missing END in bounded scene command list")


def validate_room(seg, kind):
    shapes = [ptr for cmd, ptr in commands(seg, seg.start) if cmd == 0x0a]
    if len(shapes) != 1:
        raise ValueError("primary room header does not contain exactly one room shape")
    data = seg.read(shapes[0], 24, 8)
    actual, count, entries, end = struct.unpack("<BB6xQQ", data)
    stride = 24 if kind == 2 else 16
    if actual != kind or not 0 < count <= (64 if kind == 2 else 255) or end != entries + count * stride:
        raise ValueError("Room_DrawNormal/Cullable: incompatible room type, count or entriesEnd")
    block = seg.read(entries, count * stride, 8)
    for i in range(count):
        for dl in struct.unpack_from("<QQ", block, i * stride + stride - 16):
            if dl:
                seg.read(dl, 8, 8)
    return count


def validate_scene(seg):
    # Scene_CommandPathList passes a native Path[] to Path_GetByIndex.
    # A symbol's object size supplies the extent; the command does not.
    object_sizes = {addr: size for addr, size in seg.symbols.values()}
    root = list(commands(seg, seg.start))
    roots = {seg.start}
    for cmd, ptr in root:
        if cmd == 0x18:
            size = object_sizes.get(ptr, 0)
            if not size or size > 256 or size % 8:
                raise ValueError("alternate scene header table is not a native pointer array")
            roots.update(v for v, in struct.iter_unpack("<Q", seg.read(ptr, size, 8)) if v)
    path_count = 0
    for start in roots:
        for cmd, ptr in commands(seg, start):
            if cmd != 0x0d:
                continue
            size = object_sizes.get(ptr, 0)
            if not size or size % 16:
                raise ValueError("Path_GetByIndex: incompatible native path array")
            for count, points in struct.iter_unpack("<B7xQ", seg.read(ptr, size, 8)):
                if count:
                    seg.read(points, count * 6, 2)
                path_count += 1
    return len(roots), path_count


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repack", type=Path, help="private repack directory containing link/*.2.elf")
    p.add_argument("--objects-only", action="store_true", help="only check Link and the fairy graph")
    a = p.parse_args()
    try:
        keep = Segment(a.repack / "link/gameplay_keep.2.elf", 4)
        link = Segment(a.repack / "link/object_link_child.2.elf", 6)
        child = validate_skeleton(link, "gLinkChildSkel", "gLinkChildLimbs", True)
        fairy = validate_skeleton(keep, "gFairySkel", "gFairyLimbs", False)
        frames = validate_fairy_animation(keep, fairy + 1)
        if not a.objects_only:
            for name in ("spot00_scene", "spot04_scene"):
                try:
                    print(name, "headers/paths:", validate_scene(Segment(a.repack / f"link/{name}.2.elf", 2)))
                except ValueError as exc:
                    raise ValueError(f"{name}: {exc}") from exc
            for name, kind in (("spot00_room_0", 2), ("spot04_room_0", 0),
                               ("spot04_room_1", 0), ("spot04_room_2", 0)):
                try:
                    print(name, "shape entries:", validate_room(Segment(a.repack / f"link/{name}.2.elf", 3), kind))
                except ValueError as exc:
                    raise ValueError(f"{name}: {exc}") from exc
    except (OSError, ValueError, struct.error) as exc:
        print(f"consumer audit: {exc}", file=sys.stderr)
        return 2
    print(f"Linked LP64 graph: Link {child} limbs; fairy {fairy} limbs, {frames} frames.")
    print("Partial consumer audit only: no coverage approval, cart validation, or boot.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
