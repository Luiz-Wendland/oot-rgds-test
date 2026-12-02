"""Private ARM64 build inventory and reproducibility checks."""
import hashlib
import json
from pathlib import Path
import subprocess

from oot_object_reuse import check_object, digest

SCHEMA = 1


def source_state(root):
    """Record edits without copying patch text or confidential source into JSON."""
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args])
    revision = git("rev-parse", "HEAD").decode().strip()
    patch = git("diff", "--no-ext-diff", "--no-textconv", "--binary", "HEAD", "--")
    untracked = {}
    for raw in git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0"):
        if raw:
            name = raw.decode(errors="surrogateescape")
            path = root / name
            if path.is_symlink():
                untracked[name] = hashlib.sha256(str(path.readlink()).encode(errors="surrogateescape")).hexdigest()
            elif path.is_file():
                untracked[name] = digest(path)
    return {"revision": revision, "modified": bool(patch or untracked),
            "patch_sha256": hashlib.sha256(patch).hexdigest(), "untracked": untracked}


def sdk_state(sdk):
    return digest(sdk / "provenance.txt") if sdk is not None else None


def dependencies(deps):
    if deps is None:
        return None
    paths = ("include", "lib/libdrm.a", "lib/libasound.a")
    files = [p for rel in paths for p in
             (sorted((deps / rel).rglob("*")) if (deps / rel).is_dir() else [deps / rel])
             if p.is_file()]
    inventory = [(p.relative_to(deps).as_posix(), digest(p)) for p in files]
    return hashlib.sha256(json.dumps(inventory).encode()).hexdigest()


def unit_key(row):
    kind, source = row["kind"], row["source"]
    if kind not in ("game", "platform", "assets") or not isinstance(source, str):
        raise ValueError(f"invalid unit: {kind!r} {source!r}")
    p = Path(source)
    if p.is_absolute() or ".." in p.parts or p.as_posix() != source or p.suffix != ".c":
        raise ValueError(f"invalid source path: {source!r}")
    return kind, source


def validated_objects(compiled, report):
    manifest = compiled / "manifest.json"
    if digest(manifest) != report.get("manifest_sha256"):
        raise ValueError("compile manifest missing or changed; regenerate the compile report")
    rows = json.loads(manifest.read_text())
    expected = [unit_key(item) for item in rows]
    if len(set(expected)) != len(expected):
        raise ValueError("duplicate unit in compile manifest")
    results = {}
    for item in report["results"]:
        key = unit_key(item)
        if key in results:
            raise ValueError(f"duplicate object for {key[0]}:{key[1]}")
        results[key] = item
    missing = set(expected) - results.keys()
    extra = results.keys() - set(expected)
    if missing or extra:
        raise ValueError(f"object inventory differs: missing={sorted(missing)}; unexpected={sorted(extra)}")
    used = set()
    for kind, source in expected:
        row = results[kind, source]
        relative = Path("objects", kind, source).with_suffix(".o")
        target = compiled / relative
        if row.get("ok") is not True or row.get("object") != relative.as_posix():
            raise ValueError(f"{kind}:{source}: unexpected object path or unsuccessful compilation")
        try:
            path = target.resolve(strict=True)
            if path != target or not path.is_relative_to(compiled) or not path.is_file():
                raise ValueError("object path substituted or outside the compile inventory")
            st = path.stat()
            inode = (st.st_dev, st.st_ino)
            if inode in used or st.st_nlink != 1:
                raise ValueError("object shares storage with another path")
            used.add(inode)
            if check_object(path) != row.get("sha256"):
                raise ValueError("object checksum changed")
        except (OSError, ValueError) as exc:
            raise ValueError(f"{kind}:{source}: {exc}") from exc
        yield row, path
