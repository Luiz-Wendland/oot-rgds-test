#!/usr/bin/env python3
"""ROM-free clean wire and exact cart reuse tests."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"tools"))
import oot_native_wire as w

def rejects(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("unsafe wire/cache input accepted")

spec = {n:[f"src/elf_message/{n}.o"] for n in w.HINTS}
spec.update({n:[f"baserom/{n}.o"] for n in w.RAW})
spec["n64dd"] = ["src/n64dd/a.o", "src/libleo/leo/b.o"]
w.validate_spec(spec)
rejects(lambda:w.validate_spec({**spec,"n64dd":["assets/a.o"]}))
pending = {n:w.WIRE for n in w.DEFERRED}
w.validate_pending(pending)
rejects(lambda:w.validate_pending({**pending,"unexpected":w.WIRE}))
rejects(lambda:w.validate_pending({n:r for n,r in pending.items() if n!="n64dd"}))
name = "elf_message_ydan"
raw = b"\xe0\x00\x5f\x00" + b"\x00"*12
verified = {name:w.hint_payload(name,raw,raw,raw,0,4)}
assert verified[name]["commands"] == 1
rejects(lambda:w.hint_payload(name,raw,raw[::-1],raw,0,4))
rejects(lambda:w.hint_payload(name,raw,raw,raw,0,5))
rejects(lambda:w.hint_payload(name,raw,raw,raw,4,4))
assert w.identity({"matrix":1}) != w.identity({"matrix":2})
with tempfile.TemporaryDirectory() as d:
    root = Path(d); prior=root/"prior"; prior.mkdir(); out=root/"out"; out.mkdir()
    digest=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
    cart=prior/"oot64.cart"; cart.write_bytes(b"synthetic cart")
    symbols=prior/"native-symbols.json"; symbols.write_text("{}")
    current={"port":"new","runtime_symbols":{"gIdentityMtx":1},"base_cart_sha256":"test"}
    retained={name:"byte-only"}
    report={**current,"port":"old","pack_input_identity":"match","packed":{"scene":{}},
            "retained":retained,"wire_verified":verified,"unresolved":pending,
            "coverage_complete":False,"cart_sha256":digest(cart),
            "symbols_sha256":digest(symbols),"cart_id":1}
    (prior/"asset-report.json").write_text(json.dumps(report))
    calls=[]
    check=lambda p,i:calls.append((p,i))
    def attempt(k):
        return w.reuse_pack(prior,out,k,{"scene":None},retained,verified,pending,current,check,digest)
    assert attempt("different") is None
    assert not calls
    assert attempt("match")["port"] == "new" and len(calls)==1
    assert (out/"oot64.cart").read_bytes()==cart.read_bytes()
    cart.write_bytes(b"tampered")
    rejects(lambda:attempt("match"))
print("native-clean: byte-wire contract, exact deferrals and cart reuse tests passed")
