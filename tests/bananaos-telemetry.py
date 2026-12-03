#!/usr/bin/env python3
from pathlib import Path
import runpy
m=runpy.run_path(str(Path(__file__).resolve().parents[1]/"tools/oot-bananaos-telemetry.py"))
raw="drm-driver:\tpanfrost\ndrm-client-id:\t7\ndrm-pdev:\tGPU0\ndrm-engine-fragment:\t120 ns\ndrm-cycles-vertex-tiler:\t200\ndrm-resident-memory:\t100 KiB\n"
key,c=m["panfrost_fdinfo"](raw)
assert key==("GPU0","7")
assert c["drm-engine-fragment"]=="120 ns"
assert c["drm-cycles-vertex-tiler"]=="200"
assert m["panfrost_fdinfo"](raw.replace("panfrost","other")) is None
assert m["panfrost_fdinfo"](raw.replace("drm-client-id:","other:")) is None
a=["S"]+["0"]*21
a[11]="10";a[12]="20";a[19]="30";a[21]="40"
assert m["proc_stat"]("321 (test (with) spaces) "+" ".join(a))=={
    "state":"S","user_ticks":10,"system_ticks":20,"start_ticks":30,"rss_pages":40}
assert m["proc_stat"]("321 (bad) S") is None
print("Read-only telemetry parser: Panfrost raw counters and process identity passed")
