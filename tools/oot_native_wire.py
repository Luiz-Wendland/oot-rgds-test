"""Native-clean wire contract. Explicit deferral is not semantic approval."""
import hashlib
import json
import shutil

HINTS = {
    "elf_message_field": "gOverworldNaviQuestHints",
    "elf_message_ydan": "gDungeonNaviQuestHints",
}
RAW = {
    "gameplay_object_exchange_static": "Opaque object-exchange data.",
    "bump_texture_static": "Opaque bump texture.",
    "softsprite_matrix_static": "Opaque softsprite matrix.",
    **{f"anime_model_{i}_static": "Opaque animation model." for i in range(1, 7)},
    **{f"anime_texture_{i}_static": "Opaque animation texture." for i in range(1, 7)},
}
DEFERRED = {"n64dd": "Unsupported 64DD executable segment.", **RAW}
WIRE = "no native source; explicit wire-layout review required"


def identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def validate_spec(spec):
    for name in HINTS:
        if spec.get(name) != [f"src/elf_message/{name}.o"]:
            raise ValueError(f"{name}: unexpected hint spec membership")
    for name in RAW:
        if spec.get(name) != [f"baserom/{name}.o"]:
            raise ValueError(f"{name}: unexpected raw spec membership")
    dd = spec.get("n64dd", [])
    if not dd or not all(p.startswith(("src/n64dd/", "src/libleo/")) for p in dd):
        raise ValueError("unexpected 64DD spec membership")


def hint_payload(name, original, cart_payload, section, offset, size):
    """QuestHintCmd is four u8 fields; preserve the complete original payload."""
    if name not in HINTS or not original or original != cart_payload:
        raise ValueError(f"{name}: original byte-wire payload not preserved")
    if (offset != 0 or size <= 0 or size % 4 or
            size > len(original) or size > len(section) or
            original[:size] != section[:size]):
        raise ValueError(f"{name}: invalid reference command array")
    if any(original[size:]) or any(section[size:]):
        raise ValueError(f"{name}: unexpected command padding")
    return {"format": "QuestHintCmd/u8[4]", "bytes": len(original),
            "commands": size // 4, "sha256": hashlib.sha256(original).hexdigest()}


def verify_hint(name, oot, mips, sec, rows, data, start, end):
    if sec is None:
        raise ValueError(f"{name}: reference section missing")
    matches = [r for r in rows if r[1:3] == (start, end)]
    if len(matches) != 1:
        raise ValueError(f"{name}: ambiguous original DMA file")
    _, vs, ve, rs, re = matches[0]
    if rs == 0xffffffff or re or not vs < ve:
        raise ValueError(f"{name}: missing original DMA bytes")
    syms = [(n, v, z) for n, v, z, k, b, s in mips.symbols()
            if s == sec.idx and b == 1 and k == 1 and z]
    if len(syms) != 1 or syms[0][0] != HINTS[name]:
        raise ValueError(f"{name}: unexpected exported command inventory")
    _, v, z = syms[0]
    original = (oot/"extracted/ntsc-1.1/baserom"/name).read_bytes()
    return hint_payload(name, original, bytes(data[rs:rs+ve-vs]),
                        mips.section_bytes(sec), v-sec.addr, z)


def validate_pending(pending):
    if set(pending) != set(DEFERRED) or any(v != WIRE for v in pending.values()):
        raise ValueError("unexpected native-clean wire inventory: "+str(pending))


def reuse_pack(previous, out, key, candidates, retained, verified, pending,
               current, verify_cart, digest):
    """Only identical input identity; never import a stale semantic approval."""
    if previous is None:
        return None
    previous = previous.resolve(strict=True)
    if previous == out or previous.is_relative_to(out) or out.is_relative_to(previous):
        raise ValueError("cart reuse paths must be isolated")
    old = json.loads((previous/"asset-report.json").read_text())
    if old.get("pack_input_identity") != key:
        return None
    if (set(old.get("packed", {})) != set(candidates) or
            old.get("retained") != retained or old.get("wire_verified") != verified or
            any(old.get("unresolved", {}).get(n) != r for n, r in pending.items()) or
            old.get("runtime_symbols") != current["runtime_symbols"] or
            old.get("base_cart_sha256") != current["base_cart_sha256"] or
            old.get("coverage_complete") is not (not old.get("unresolved"))):
        raise ValueError("matching cart cache has inconsistent inventory")
    cart, symbols = previous/"oot64.cart", previous/"native-symbols.json"
    if any(p.is_symlink() or not p.is_file() for p in (cart, symbols)):
        raise ValueError("cart cache must contain ordinary files")
    if digest(cart) != old["cart_sha256"] or digest(symbols) != old["symbols_sha256"]:
        raise ValueError("cart cache checksum mismatch")
    verify_cart(cart, old["cart_id"])
    for p in (cart, symbols):
        shutil.copyfile(p, out/p.name)
    result = {**old, **current, "pack_reused_from": old["port"]}
    (out/"asset-report.json").write_text(json.dumps(result, indent=2)+"\n")
    return result
