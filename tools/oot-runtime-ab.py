#!/usr/bin/env python3
"""Compare workload counters from matched, player-selected OoT log windows."""
import argparse
import json
from pathlib import Path
import re
import sys

import native_proc

COMMON = {"tasks": "tasks", "presents": "presents", "readbacks": "readbacks"}
FORMATS = {
    "[zc]": ("worker", {**COMMON, "depth_queries": "depth_queries", "color_syncs": "color_syncs"}),
    "[rgds-native]": ("in_process", {**COMMON, "depth": "depth_queries", "color_sync": "color_syncs"}),
}
MATCH = ("scene", "input_sequence", "resolution", "target_fps", "firmware", "profile")

def load_capture(manifest):
    meta = json.loads(manifest.read_text())
    if not isinstance(meta, dict) or any(not isinstance(meta.get(k), str) or not meta[k].strip()
                                        for k in (*MATCH, "build", "log")):
        raise ValueError("missing nonempty capture metadata")
    first, last = meta.get("first_line"), meta.get("last_line")
    if type(first) is not int or type(last) is not int or not 0 < first < last:
        raise ValueError("provide explicit first_line and last_line (1-based inclusive)")
    samples = []
    with (manifest.parent / meta["log"]).open() as stream:
        for i, line in enumerate(stream, 1):
            if i < first:
                continue
            if i > last:
                break
            for tag, (route, schema) in FORMATS.items():
                if not line.startswith(tag + " tasks="):
                    continue
                fields = re.findall(r"(\w+)=(\d+)(?=\s|$)", line)
                values = {k: int(v) for k, v in fields}
                if len(fields) != len(values) or not schema.keys() <= values.keys():
                    raise ValueError(f"malformed counters at line {i}")
                if route != meta.get("backend"):
                    raise ValueError(f"unexpected backend or mixed sessions at line {i}")
                row = {dest: values[src] for src, dest in schema.items()}
                if samples and (any(row[k] < samples[-1][k] for k in row) or
                                row["tasks"] == samples[-1]["tasks"]):
                    raise ValueError(f"counter reset or repeated task snapshot at line {i}")
                samples.append(row)
    if len(samples) < 2:
        raise ValueError("need at least two matching cumulative samples per window")
    return meta, {k: samples[-1][k] - samples[0][k] for k in samples[0]}, len(samples)

def compare(left, right):
    a, old, old_n = load_capture(left)
    b, new, new_n = load_capture(right)
    if (a["backend"], b["backend"]) != ("worker", "in_process"):
        raise ValueError("capture order is worker, in_process")
    for field in MATCH:
        if a[field] != b[field]:
            raise ValueError(f"unmatched configuration: {field}")
    if old["tasks"] != new["tasks"]:
        raise ValueError("unmatched submitted task counts; trim both line ranges to equal workloads")
    result = {
        "conditions": {key: a[key] for key in MATCH},
        "worker": {"build": a["build"], "samples": old_n, "counters": old},
        "in_process": {"build": b["build"], "samples": new_n, "counters": new},
        "in_process_minus_worker": {k: new[k] - old[k] for k in old},
        "limits": "Counters only. Present submissions are not swaps, panel flips or FPS. "
                  "Scene/input metadata is operator supplied; equal task counts are necessary, not proof of identical frames.",
    }

    if "proc_log" in a or "proc_log" in b:
        if any(not isinstance(m.get("proc_log"), str) or not m["proc_log"].strip() for m in (a, b)):
            raise ValueError("provide proc_log for both complete captures")
        pa = native_proc.load(left.parent / a["proc_log"])
        pb = native_proc.load(right.parent / b["proc_log"])
        if "worker" not in pa["roles"] or "worker" in pb["roles"]:
            raise ValueError("proc captures require the worker role only on the worker route")
        if (pa["samples"] != pb["samples"] or
            abs(pa["elapsed_seconds"] - pb["elapsed_seconds"]) > min(pa["elapsed_seconds"], pb["elapsed_seconds"]) / 10):
            raise ValueError("proc windows differ in sample count or duration (>10%)")
        result["resources"] = {
            "worker": pa, "in_process": pb,
            "in_process_minus_worker_mean_cpu_cores": pb["mean_cpu_cores"] - pa["mean_cpu_cores"],
            "limits": "Caller selects roles and the matching window. RSS is sampled per process "
                      "and may include shared pages; do not sum it. No GPU or panel measurements.",
        }
    return result

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("worker", type=Path)
    p.add_argument("in_process", type=Path)
    a = p.parse_args()
    try:
        print(json.dumps(compare(a.worker, a.in_process), indent=2))
    except (OSError, ValueError) as exc:
        print(f"runtime A/B: {exc}", file=sys.stderr)
        return 2
    return 0

if __name__ == "__main__":
    sys.exit(main())
