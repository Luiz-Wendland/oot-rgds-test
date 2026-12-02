"""Exercise build provenance and mixed-object refusals without private inputs."""
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from oot_build_gates import source_state, validated_objects
from oot_object_reuse import digest


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def rejects(root, report, message):
    try:
        list(validated_objects(root, report))
    except (ValueError, OSError) as exc:
        assert message in str(exc), exc
    else:
        raise AssertionError("expected refusal: " + message)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    src = root / "unit.c"
    src.write_text("int harmless_fixture(void) { return 1; }\n")
    obj = root / "objects/game/src/unit.o"
    obj.parent.mkdir(parents=True)
    cc = shlex.split(sys.argv[1]) if len(sys.argv) > 1 else ["aarch64-linux-gnu-gcc"]
    run(*cc, "-c", str(src), "-o", str(obj))
    good = obj.read_bytes()
    expected = {"kind": "game", "source": "src/unit.c"}
    manifest = root / "manifest.json"
    manifest.write_text(json.dumps([expected]))
    result = {**expected, "object": "objects/game/src/unit.o", "ok": True, "sha256": digest(obj)}
    report = {"manifest_sha256": digest(manifest), "results": [result]}
    assert list(validated_objects(root, report)) == [(result, obj)]
    rejects(root, {**report, "results": [result, result]}, "duplicate object")
    rejects(root, {**report, "results": []}, "missing=")
    obj.write_bytes(good + b"stale")
    rejects(root, report, "checksum changed")
    arm = root / "arm32.o"
    if len(sys.argv) > 2:
        run(*shlex.split(sys.argv[2]), "-c", str(src), "-o", str(arm))
    else:
        run("cc", "-c", str(src), "-o", str(arm))
    obj.write_bytes(arm.read_bytes())
    rejects(root, {**report, "results": [{**result, "sha256": digest(obj)}]}, "expected a relocatable AArch64")
    obj.unlink()
    rejects(root, report, "No such file")
    obj.symlink_to(arm)
    rejects(root, report, "object path substituted")
    manifest.write_text(json.dumps([]))
    rejects(root, report, "manifest missing or changed")

    repo = root / "source"
    repo.mkdir()
    run("git", "init", "-q", str(repo))
    tracked = repo / "tracked.c"
    tracked.write_text("old")
    run("git", "-C", str(repo), "add", "tracked.c")
    run("git", "-C", str(repo), "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
        "commit", "-qm", "fixture")
    clean = source_state(repo)
    assert not clean["modified"]
    tracked.write_text("new")
    modified = source_state(repo)
    assert modified["modified"] and modified["revision"] == clean["revision"]
    assert modified["patch_sha256"] != clean["patch_sha256"]
    tracked.write_text("old")
    (repo / "untracked.c").write_text("another fixture")
    assert source_state(repo)["untracked"].keys() == {"untracked.c"}
print("Build gates: source edits and missing, duplicate, stale, substituted and foreign objects rejected")
