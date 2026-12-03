#!/usr/bin/env python3
from pathlib import Path
import sys
import tempfile
import json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
from native_local import SDK_ARCHIVES, digest, sdk_inputs, verify_sdk_pair
with tempfile.TemporaryDirectory() as td:
    root=Path(td)
    a=root/"local";b=root/"ci";a.mkdir();b.mkdir()
    pin="a"*40
    def manifest(path,version,prefix):
        names=[k for k in SDK_ARCHIVES if not k.startswith("banana-rgds-plus-") or k.endswith(version+".update.tar")]
        path.write_text(f"BananaOS RG DS Plus v{version}; Buildroot 2026.02.3\n"+
                        "".join(f"{SDK_ARCHIVES[k]}  {prefix}/{k}\n" for k in names))
    manifest(a/"provenance.txt","0.6.0","/home/user/downloads")
    manifest(b/"provenance.txt","0.6.0","/runner/cache")
    def receipt():
        (b/"native-recipe.json").write_text(json.dumps({"renderer":pin,"sdk_sha256":digest(b/"provenance.txt")}))
    receipt()
    assert digest(a/"provenance.txt")!=digest(b/"provenance.txt")
    verify_sdk_pair(a,b,pin)
    manifest(b/"provenance.txt","0.5.3.6","/runner/cache");receipt()
    try:verify_sdk_pair(a,b,pin)
    except ValueError:pass
    else:raise AssertionError("cross-firmware package accepted")
    manifest(b/"provenance.txt","0.6.0","/runner/cache")
    # Do not regenerate receipt: the published manifest checksum must match.
    try:verify_sdk_pair(a,b,pin)
    except ValueError:pass
    else:raise AssertionError("tampered package provenance accepted")
print("SDK package identity: equivalent host paths pass, wrong release and tampered provenance reject")
