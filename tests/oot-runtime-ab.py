#!/usr/bin/env python3
import json
from pathlib import Path
import subprocess
import sys
import tempfile

tool = Path(__file__).resolve().parents[1] / "tools/oot-runtime-ab.py"
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    old = (
        "[zc] tasks=120 presents=100 draws=90 readbacks=40 depth_queries=30 color_syncs=4\n"
        "[zc] tasks=240 presents=210 draws=210 readbacks=95 depth_queries=65 color_syncs=9\n"
    )
    new = (
        "[rgds-native] tasks=240 presents=220 swaps=200 readbacks=60 depth=60 color_sync=1 menu=0\n"
        "[rgds-native] tasks=360 presents=330 swaps=318 readbacks=90 depth=89 color_sync=2 menu=0\n"
    )
    profile = "canonical"
    def write(name, backend, content, **extra):
        (tmp / f"{name}.log").write_text(content)
        setup = dict(backend=backend, build=name, log=name + ".log", first_line=1, last_line=2,
                     scene="Kokiri", input_sequence="fixture", resolution="320x240",
                     target_fps="20", firmware="fixture", profile=profile)
        setup.update(extra)
        (tmp / f"{name}.json").write_text(json.dumps(setup))

    def run():
        return subprocess.run([sys.executable, tool, tmp / "a.json", tmp / "b.json"], text=True, capture_output=True)

    write("a", "worker", old)
    write("b", "in_process", new)
    out = run()
    assert out.returncode == 0, out.stderr
    delta = json.loads(out.stdout)["in_process_minus_worker"]
    assert delta == dict(tasks=0, presents=0, readbacks=-25, depth_queries=-6, color_syncs=-4)
    write("b", "in_process", new, resolution="640x480")
    assert "unmatched configuration" in run().stderr
    write("b", "in_process", new.replace("tasks=360", "tasks=361"))
    assert "unmatched submitted task counts" in run().stderr
    write("b", "in_process", new.replace("readbacks=90", "readbacks=59"))
    assert "counter reset" in run().stderr
    write("b", "in_process", new + old, last_line=4)
    assert "mixed sessions" in run().stderr
print("Runtime A/B counters: normalization, matched windows and rejection gates passed.")
