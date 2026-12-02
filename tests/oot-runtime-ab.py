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
    a_proc = ("rgds-proc-v1 100 4096\n"
              "0 10.00 game 12 987 15 5 10\n0 10.00 worker 13 989 0 0 10\n"
              "1 12.00 game 12 987 95 25 20\n1 12.00 worker 13 989 45 5 30\ndone 2\n")
    b_proc = ("rgds-proc-v1 100 4096\n"
              "0 52.00 game 20 4 2 1 25\n1 54.00 game 20 4 87 6 23\ndone 2\n")
    (tmp / "a.proc").write_text(a_proc)
    (tmp / "b.proc").write_text(b_proc)
    write("a", "worker", old, proc_log="a.proc")
    write("b", "in_process", new, proc_log="b.proc")
    out = run()
    assert out.returncode == 0, out.stderr
    r = json.loads(out.stdout)["resources"]
    assert abs(r["in_process_minus_worker_mean_cpu_cores"] + 0.30) < 1e-9
    assert r["worker"]["roles"]["worker"]["peak_sampled_rss_bytes"] == 122880
    assert r["in_process"]["roles"]["game"]["peak_sampled_rss_bytes"] == 102400
    for corrupt, reason in [
        (b_proc.replace("1 54.00 game 20 4", "1 54.00 game 20 5"), "proc restart"),
        (b_proc.replace("done 2\n", ""), "incomplete proc capture"),
        (b_proc.replace("54.00", "59.00"), "proc windows differ"),
    ]:
        (tmp / "b.proc").write_text(corrupt)
        assert reason in run().stderr
print("Runtime A/B counters: normalization, matched windows and rejection gates passed.")
