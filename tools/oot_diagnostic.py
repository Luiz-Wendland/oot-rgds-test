"""Diagnostic boot policy: coverage warnings are not integrity failures."""
import re
import struct
from elfmini import Elf, SHF_ALLOC, SHT_PROGBITS

LAYOUT = re.compile(r"layout changed \(\d+ exported offsets\); review whole/partial DMA and hardcoded offsets")
WIRE = "no native source; explicit wire-layout review required"

def diagnostic_policy(pack, defer_wire=()):
    """Allow only complete packed layouts awaiting semantic review.
    Whole retained wire files may be explicitly deferred by name, not
    automatically approved. All structural/inventory errors stay fatal.
    """
    pending = pack.get("unresolved")
    packed = pack.get("packed")
    deltas = pack.get("layout_deltas")
    retained = pack.get("retained")
    if (pack.get("coverage_complete") is not False or not isinstance(pending, dict)
            or not pending or not isinstance(packed, dict) or not packed
            or not isinstance(deltas, dict) or not isinstance(retained, dict)):
        raise ValueError("diagnostic mode requires an incomplete, structurally packed cart")
    if len(set(defer_wire)) != len(defer_wire):
        raise ValueError("duplicate --defer-wire segment")
    deferred = set(defer_wire)
    if any(not isinstance(n, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",n)
           for n in deferred):
        raise ValueError("invalid deferred wire name")
    layout, wire, blocked = [], [], {}
    for name, reason in pending.items():
        if (isinstance(reason,str) and LAYOUT.fullmatch(reason)
                and name in packed and name in deltas and name not in retained):
            layout.append(name)
        elif reason == WIRE and name not in packed and name not in retained:
            if name in deferred:
                wire.append(name)
            else:
                blocked[name] = reason + " (explicit --defer-wire NAME required)"
        else:
            blocked[name] = reason
    if blocked:
        raise ValueError("diagnostic blocked by specific non-layout entries: " +
                         "; ".join(f"{n}: {r}" for n,r in sorted(blocked.items())))
    if set(wire) != deferred:
        raise ValueError("--defer-wire must name exactly the explicitly deferred wire entries")
    return {"layout_pending": sorted(layout), "wire_deferred": sorted(wire),
            "unresolved_count": len(pending)}

def linked_cart_id(path):
    e=Elf(path)
    if e.bits != 64 or e.e != "<" or struct.unpack_from("<HH", e.data, 16)!=(2,183):
        raise ValueError("expected AArch64 ELF64 executable for cart identity")
    symbols=[(v,z,s) for n,v,z,k,b,s in e.symbols()
             if n=="port_native_cart_id" and k==1 and b==1]
    if len(symbols)!=1:
        raise ValueError("missing or ambiguous executable cart identity")
    v,z,i=symbols[0]
    if z!=4 or not 0<i<len(e.sections):
        raise ValueError("invalid cart identity symbol")
    sec=e.sections[i]
    off=v-sec.addr
    if not sec.flags&SHF_ALLOC or sec.type!=SHT_PROGBITS or not 0<=off<=sec.size-4:
        raise ValueError("cart identity outside allocated data")
    return struct.unpack_from("<I",e.data,sec.off+off)[0]

def matrix_binding(path, pack):
    expected=pack.get("runtime_symbols")
    if not isinstance(expected,dict) or set(expected)!={"gIdentityMtx"}:
        raise ValueError("cart lacks verified runtime matrix address")
    actual={n:v for n,v,z,k,b,s in Elf(path).symbols()
            if n in expected and b==1 and k==1 and s!=0 and z}
    if actual!=expected:
        raise ValueError("runtime matrix address changed after final link")
