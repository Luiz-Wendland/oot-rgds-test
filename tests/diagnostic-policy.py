"""ROM-free coverage classification and final-command substitution regression."""
import copy
import hashlib
import json
import subprocess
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

# Exact recorded SDK-cache exception. The helper uses git show for source
# identity; mock only the pinned commit identity by creating a real fixture
# repository and replacing the constant in the helper's globals.
from oot_build_gates import source_state
verify=tool["verify_resume_sources"]
with tempfile.TemporaryDirectory() as d:
    root=pathlib.Path(d).resolve()
    sdk=root/"tools/rgds_sdk.py"
    sdk.parent.mkdir()
    sdk.write_text("VALUE = 17\n")
    subprocess.run(["git","init","-q",str(root)],check=True)
    subprocess.run(["git","-C",str(root),"add","."],check=True)
    subprocess.run(["git","-C",str(root),"-c","user.name=fixture","-c","user.email=fixture@example.invalid",
                    "commit","-qm","sdk fixture"],check=True)
    cache=root/tool["SDK_CACHE"]
    cache.parent.mkdir()
    cache.write_bytes(b"synthetic untracked SDK cache")
    state=source_state(root)
    verify.__globals__["LOCAL_RENDERER"]=state["revision"]
    clean=dict(state,modified=False,untracked={})
    sources={"port":clean,"decomp":clean,"renderer":state}
    roots={k:str(root) for k in sources}
    plan={"build_sources":sources,"build_checkouts":roots,"inputs":[]}
    pack={"source_states":{k:sources[k] for k in ("port","decomp")}}
    compile_report={"build_inputs":{"sources":sources,"checkouts":roots}}
    report={k:state["revision"] for k in ("port","decomp","renderer","native_platform")}
    def check(accept):
        return verify(plan,pack,compile_report,report,accept)
    def refused(accept=True):
        try:check(accept)
        except ValueError:return
        raise AssertionError("accepted invalid cache provenance")
    refused(False)
    accepted=check(True)
    assert len(accepted)==1 and accepted[0]["sha256"]==hashlib.sha256(cache.read_bytes()).hexdigest()
    assert state["modified"] and state["untracked"] # preserve original evidence
    plan["inputs"]=[{"path":str(cache)}]
    refused()
    plan["inputs"]=[]
    cache.write_bytes(b"changed")
    refused()
    cache.write_bytes(b"synthetic untracked SDK cache")
    original=copy.deepcopy(state)
    state["untracked"]["other.py"]="0"*64
    refused()
    state.clear();state.update(original)
    state["patch_sha256"]="0"*64
    refused()
    state.clear();state.update(original)
    sdk.write_text("VALUE = 18\n")
    refused()
print("Diagnostic resume: exact recorded SDK-cache exception; rejects tracked edits, other files, changed cache, and explicit cache input")
