"""ROM-free coverage classification and final-command substitution regression."""
import json
import pathlib
import runpy
import shutil
import sys
import tempfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/"tools"))
from oot_diagnostic import diagnostic_policy
tool=runpy.run_path(str(pathlib.Path(__file__).resolve().parents[1]/"tools/oot-arm64-diagnostic.py"))
layout="layout changed (9 exported offsets); review whole/partial DMA and hardcoded offsets"
wire="no native source; explicit wire-layout review required"
pack={"coverage_complete":False,"packed":{"scene":{}},"retained":{},"layout_deltas":{"scene":{}},
      "unresolved":{"scene":layout}}
assert diagnostic_policy(pack)=={"layout_pending":["scene"],"wire_deferred":[],"unresolved_count":1}
def reject(data,flags=()):
    try:diagnostic_policy(data,flags)
    except ValueError:return
    raise AssertionError("accepted invalid diagnostic input")
reject(dict(pack,coverage_complete=True))
reject(dict(pack,layout_deltas={}))
reject(dict(pack,packed={}))
reject(dict(pack,unresolved={"scene":"missing native exported symbols: thing"}))
reject(dict(pack,unresolved={"scene":layout,"room":"partial source coverage or missing reference segment"}))
w=dict(pack,unresolved={"scene":layout,"raw_texture":wire})
reject(w)
assert diagnostic_policy(w,["raw_texture"])["wire_deferred"]==["raw_texture"]
reject(w,["raw_texture","fake"])
reject(pack,["scene"])
with tempfile.TemporaryDirectory() as d:
    old=pathlib.Path(d)/"old";new=pathlib.Path(d)/"new"
    cc=pathlib.Path(shutil.which("cc")).absolute()
    obj=old/"game.o";ident=old/"gen/native_identity.o"
    cmd=[str(cc),"-no-pie","-Wl,-Ttext-segment=0x80400000","-o",str(old/"native-raw.elf"),
         str(obj),str(ident),"-lm","-Wl,-Map="+str(old/"native.map")]
    p={"inputs":[{"path":str(cc),"role":"compiler"},{"path":str(obj),"role":"prepared link object"},
                 {"path":str(ident),"role":"generated object"}],"commands":{"final":cmd}}
    result=tool["replaced_final"](p,old,new)
    assert str(obj) in result and str(new/"native_identity.o") in result
    assert str(new/"native-raw.elf") in result and "-Wl,-Map="+str(new/"native.map") in result
    assert str(ident) not in result
    for bad in ("@other.rsp","-specs=/tmp/unverified","/tmp/unverified.o"):
        p["commands"]["final"]=cmd+[bad]
        try:tool["replaced_final"](p,old,new)
        except ValueError:pass
        else:raise AssertionError("accepted untracked linker input")
print("Diagnostic policy: only semantic layout warnings, explicit wire deferrals, exact prepared link command")
