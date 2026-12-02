"""ROM-free check-only test. The recorded program must never be executed."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "tools"))
from oot_relink_plan import Plan

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    file = work / "object.o"
    file.write_bytes(b"placeholder object")
    linked = work / "alias.o"
    linked.symlink_to(file.name)
    plan_path = work / "relink-plan.json"
    plan = Plan(plan_path, {"profile": "test-only"})
    plan.track(file, "compiled object")
    plan.track(linked, "explicit link library")
    plan.data["link_objects"] = [str(file)]
    cmd = [sys.executable, "-c", f"open({str(work / 'must-not-run')!r},'w').close()"]
    plan.command("discovery", cmd)
    plan.command("final", cmd)
    plan.data["status"] = "verified"
    plan.write()
    check = [sys.executable, str(root / "tools/oot-arm64-link.py"), "--check-only", str(plan_path)]
    def run(**kwargs):
        r = subprocess.run(check, capture_output=True, text=True, **kwargs)
        assert not (work / "must-not-run").exists()
        return r
    assert run().returncode == 0
    assert "environment changed: SOURCE_DATE_EPOCH" in run(env={
        **os.environ, "SOURCE_DATE_EPOCH": "784193"}).stderr
    other = work / "copy.o"
    other.write_bytes(file.read_bytes())
    linked.unlink()
    linked.symlink_to(other.name)
    file.write_bytes(b"changed")
    r = run()
    assert r.returncode != 0 and "target changed:" in r.stderr and "content changed:" in r.stderr
    file.unlink()
    assert "missing or unreadable:" in run().stderr
    plan.data["status"] = "failed"
    plan.write()
    assert "previous link did not finish validation" in run().stderr
    assert plan_path.stat().st_mode & 0o077 == 0
    print("Relink receipt verified: mutation, missing input, symlink drift, environment and no execution")
