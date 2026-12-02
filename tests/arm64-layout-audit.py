import runpy
import sys
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"tools"))
compare=runpy.run_path(str(root/"tools/oot-arm64-layout-audit.py"))["compare"]
a={"same":[{"size":8,"relocations":[4]}],"grown":[{"size":16,"relocations":[4]}],
   "shifted":[{"size":16,"relocations":[4]}],"missing":[{"size":4,"relocations":[]}]}
b={"same":[{"size":8,"relocations":[4]}],"grown":[{"size":32,"relocations":[8]}],
   "shifted":[{"size":16,"relocations":[8]}]}
r={x["symbol"]:x["status"] for x in compare(a,b)}
assert r=={"same":"same_size_and_relocation_offsets_unverified","grown":"size_changed",
           "shifted":"relocations_changed","missing":"missing_or_ambiguous"}
print("layout inventory separates size, relocation and unresolved symbols")
