#!/usr/bin/env python3
"""Analyze same-binary BananaOS A/B logs; no physical flip or 1% low claim."""
import argparse
import math
from pathlib import Path
import re
import statistics as stats
import sys

VERSIONS = ("0.5.3.6", "0.6.0")
WINDOW = re.compile(r"^\[native-frame-window\] target=(\d+) host_fps=([\d.]+) canonical=(\d+) interpolated=(\d+) dropped=(\d+) max_ms=([\d.]+)$", re.M)
SCENE = re.compile(r"^\[rgds-scene\].*?scene=(-?\d+) room=(-?\d+) pause=(-?\d+)", re.M)
WARMUP = 5
TAIL = 1
MIN_WINDOWS = 25

def summarize(log, target):
    if "Fim do teste (45 s)." not in log:
        raise ValueError("missing normal 45-second completion")
    if not re.search(r"\[rgds-native-fi\] enabled=1 target="+str(target)+r"\b", log):
        raise ValueError("unexpected FI target")
    if "[native-dobra] requested=1" not in log or "GPU 320x240" not in log:
        raise ValueError("Dobra or resolution mismatch")
    if not re.search(r"\[rgds-preflight\] opt_profile=replay\b", log):
        raise ValueError("not the Replay profile")
    scenes = SCENE.findall(log)
    if not scenes or set(scenes) != {("85", "0", "0")}:
        raise ValueError(f"unexpected Kokiri scene/room/pause: {scenes}")
    options = [l for l in log.splitlines() if l.startswith("opcoes: language=")]
    if len(options)!=1 or not all(re.search(r"(?:^| )"+k+r"="+v+r"(?: |$)",options[0])
                                   for k,v in (("fixed_resolution","1"),("max_resolution","320"),("retro_filter","0"))):
        raise ValueError("missing fixed 320x240/filter settings")
    rows = [(int(t),float(f),int(c),int(i),int(d),float(m)) for t,f,c,i,d,m in WINDOW.findall(log)]
    if any(r[0]!=target for r in rows):
        raise ValueError("target changed during measurement")
    if any(not math.isfinite(r[1]) or r[1]<=0 or not math.isfinite(r[5]) for r in rows):
        raise ValueError("invalid frame-window metrics")
    rows = rows[WARMUP:-TAIL]
    if len(rows)<MIN_WINDOWS:
        raise ValueError(f"too few full steady-state windows: {len(rows)}")
    fps = [r[1] for r in rows]
    return {"windows":len(rows), "mean":stats.mean(fps), "median":stats.median(fps),
            "min":min(fps), "max":max(fps), "pct58":100*sum(f>=58 for f in fps)/len(fps),
            "canonical":sum(r[2] for r in rows), "interpolated":sum(r[3] for r in rows),
            "dropped":sum(r[4] for r in rows), "worst_interval":max(r[5] for r in rows)}

def load(root, version, target):
    if (root/"firmware.txt").read_text().strip()!=version or (root/"board.txt").read_text().strip()!="rgds-plus":
        raise ValueError("firmware/board evidence mismatch")
    out=[]
    for i in (1,2,3):
        d=root/f"r{i}-{target}"
        if (d/"exit-code.txt").read_text().strip()!="0":
            raise ValueError(f"nonzero game exit: {d}")
        libs=(d/"runtime-libs.txt").read_text().splitlines()
        if not libs or not any("libEGL" in p for p in libs) or not any("libGLES" in p for p in libs):
            raise ValueError(f"missing mapped EGL/GLES evidence: {d}")
        if any("libmali" in p.lower() or not p.startswith(("/usr/lib/","/lib/")) for p in libs):
            raise ValueError(f"foreign/non-system graphics or audio library: {d}")
        if not (d/"runtime-libs.sha256").read_text().strip():
            raise ValueError(f"missing mapped library hashes: {d}")
        out.append(summarize((d/"session.log").read_text(errors="replace"),target))
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("results",type=Path)
    a=p.parse_args()
    roots=[a.results/v for v in VERSIONS]
    if (roots[0]/"inputs.sha256").read_bytes()!=(roots[1]/"inputs.sha256").read_bytes():
        raise ValueError("different game/renderer/config/cart hashes: not a firmware-only A/B")
    print("Same package/config hash manifest on both firmwares.")
    print("Statistics of host_fps windows after excluding first 5 and last 1; not physical panel flips.")
    for target in (20,60):
        vals=[load(root,v,target) for root,v in zip(roots,VERSIONS)]
        print(f"\nTarget {target} Hz")
        for v,runs in zip(VERSIONS,vals):
            for i,r in enumerate(runs,1):
                print(f"{v} r{i}: n={r['windows']} mean={r['mean']:.2f} median={r['median']:.2f} "
                      f"range={r['min']:.2f}..{r['max']:.2f} pct>=58={r['pct58']:.1f}% "
                      f"canonical={r['canonical']} FI={r['interpolated']} dropped={r['dropped']} "
                      f"worst_reported_interval_ms={r['worst_interval']:.2f}")
        a_med,b_med=[stats.median(r["mean"] for r in runs) for runs in vals]
        print(f"Median of run means: A={a_med:.2f} B={b_med:.2f} delta={b_med-a_med:+.2f} ({100*(b_med/a_med-1):+.1f}%)")
    print("\nInspect mapped Mesa/Panfrost hashes, thermal/frequency snapshots, audio and two-panel scanout separately.")
    print("A full firmware A/B cannot uniquely attribute the change to one Mesa patch.")
    return 0
if __name__=="__main__":
    try:sys.exit(main())
    except (OSError,ValueError) as e:
        print(f"A/B rejected: {e}",file=sys.stderr);sys.exit(1)
