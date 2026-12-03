#!/usr/bin/env python3
"""Read-only 1 Hz supplementary telemetry for an existing private OoT process.

No EGL context, GPU jobs, clock changes, driver swaps, profiling writes or
pixel capture. Pair monotonic_ns with the game's [rgds-telemetry] log.
"""
import argparse
import glob
import json
import os
from pathlib import Path
import re
import sys
import time

def read(path):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return None

def fields(text):
    return dict((k.strip(),v.strip()) for line in (text or "").splitlines()
                if ":" in line for k,v in [line.split(":",1)])

def proc_stat(text):
    if not text or ")" not in text:
        return None
    # Comm may contain spaces and parentheses; the final ')' ends field 2.
    a=text.rsplit(")",1)[1].split()
    if len(a)<22:
        return None
    try:
        return {"state":a[0],"user_ticks":int(a[11]),"system_ticks":int(a[12]),
                "start_ticks":int(a[19]),"rss_pages":int(a[21])}
    except ValueError:
        return None

def panfrost_fdinfo(text):
    f=fields(text)
    if f.get("drm-driver")!="panfrost" or not f.get("drm-client-id","").isdigit():
        return None
    # A client ID belongs to a DRM device. Keep raw kernel units and
    # never sum counters across engines or label their max GPU total.
    key=(f.get("drm-pdev") or f.get("drm-minor") or "single-panfrost-device",
         f["drm-client-id"])
    counters={k:v for k,v in f.items() if k.startswith((
        "drm-engine-","drm-cycles-","drm-maxfreq-","drm-curfreq-",
        "drm-memory-","drm-total-","drm-resident-","drm-active-","drm-shared-"))}
    return key,counters

def collect_clients(pid):
    clients={}
    for path in sorted(glob.glob(f"/proc/{pid}/fdinfo/[0-9]*")):
        parsed=panfrost_fdinfo(read(path))
        if parsed:
            key,counters=parsed
            # Dup'd FDs refer to the same client, not another GPU workload.
            if key not in clients:
                clients[key]={"device":key[0],"client_id":key[1],
                              "counters":counters}
    return list(clients.values())

def discover_gpu():
    candidates=[]
    for p in sorted(Path("/sys/class/devfreq").glob("*")):
        name=(p.name+" "+(read(p/"name") or "")).lower()
        if any(x in name for x in ("gpu","mali","panfrost")):
            candidates.append(p)
    return candidates

def paths_values(patterns):
    return {p:read(p) for pattern in patterns for p in sorted(glob.glob(pattern))}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--pid",required=True,type=int)
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--seconds",type=int,default=60)
    p.add_argument("--read-global-load",action="store_true",
                   help="Separate diagnostic ONLY: read existing devfreq load node; do not combine with an in-game reader.")
    a=p.parse_args()
    if a.pid<=1 or not 1<=a.seconds<=3600:
        p.error("invalid PID or duration (1..3600 seconds)")
    initial=proc_stat(read(f"/proc/{a.pid}/stat"))
    if initial is None:
        p.error("game PID is not readable")
    try:os.nice(19)
    except OSError:pass
    gpu=discover_gpu()
    g=gpu[0] if len(gpu)==1 else None
    profiles=sorted(glob.glob("/sys/bus/platform/drivers/panfrost/*.gpu/profiling"))
    patterns=["/sys/class/thermal/thermal_zone*/type","/sys/class/thermal/thermal_zone*/temp",
              "/sys/devices/system/cpu/cpufreq/policy*/scaling_cur_freq",
              "/sys/devices/system/cpu/cpufreq/policy*/scaling_min_freq",
              "/sys/devices/system/cpu/cpufreq/policy*/scaling_max_freq",
              "/sys/devices/system/cpu/cpufreq/policy*/scaling_governor",
              "/sys/class/power_supply/*/status","/sys/class/power_supply/*/capacity",
              "/sys/class/power_supply/*/temp","/sys/class/power_supply/*/voltage_now",
              "/sys/class/power_supply/*/current_now"]
    meta={"type":"metadata","pid":a.pid,"process_start_ticks":initial["start_ticks"],
          "firmware":read("/etc/banana/version"),"board":read("/etc/banana/board"),
          "kernel":os.uname().release,"clock":"CLOCK_MONOTONIC",
          "ticks_per_second":os.sysconf("SC_CLK_TCK"),"page_bytes":os.sysconf("SC_PAGE_SIZE"),
          "gpu_devfreq_candidates":[str(x) for x in gpu],
          "global_load_node_exists":bool(g and (g/"load").exists()),
          "global_load_mode":"separate_diagnostic" if a.read_global_load else "use_game_log",
          "profiling_nodes":profiles,
          "trace_devfreq_monitor_available":any(Path(x).exists() for x in (
              "/sys/kernel/tracing/events/devfreq/devfreq_monitor/id",
              "/sys/kernel/debug/tracing/events/devfreq/devfreq_monitor/id"))}
    os.umask(0o077)
    with a.out.open("x",encoding="utf-8",buffering=1) as out:
        def emit(row):
            out.write(json.dumps(row,separators=(",",":"))+"\n")
        emit(meta)
        deadline=time.monotonic_ns()
        stop=deadline+a.seconds*1_000_000_000
        while deadline<stop:
            start=time.monotonic_ns()
            process=proc_stat(read(f"/proc/{a.pid}/stat"))
            if not process or process["start_ticks"]!=initial["start_ticks"] or process["state"]=="Z":
                emit({"type":"end","monotonic_ns":start,"reason":"process_exited_or_replaced"})
                break
            cpus=[l for l in (read("/proc/stat") or "").splitlines()
                  if re.match(r"^cpu(?:\d+)?\s",l)]
            mem=fields(read("/proc/meminfo"))
            status=fields(read(f"/proc/{a.pid}/status"))
            row={"type":"sample","monotonic_ns":start,"process":process,
                 "cpu_ticks":cpus,"ram":{k:mem.get(k) for k in ("MemTotal","MemAvailable","SwapTotal","SwapFree")},
                 "process_memory":{k:status.get(k) for k in ("VmRSS","VmHWM","RssAnon","RssFile","Threads")},
                 "sensors":paths_values(patterns),"panfrost_clients":collect_clients(a.pid),
                 "profiling":{x:read(x) for x in profiles}}
            if g:
                row["gpu_devfreq"]={k:read(g/k) for k in ("cur_freq","min_freq","max_freq","governor")}
                if a.read_global_load:
                    row["gpu_devfreq"]["raw_load"]=read(g/"load")
            else:
                row["gpu_devfreq"]=None
            row["sample_end_ns"]=time.monotonic_ns()
            emit(row)
            deadline+=1_000_000_000
            # Never burst catch-up readings after a slow sample.
            now=time.monotonic_ns()
            if deadline<=now:
                deadline+=((now-deadline)//1_000_000_000+1)*1_000_000_000
            if deadline<stop:
                time.sleep(max(0,(deadline-time.monotonic_ns())/1e9))
    return 0

if __name__=="__main__":
    try:
        sys.exit(main())
    except (OSError,ValueError) as e:
        print(f"telemetry: {e}",file=sys.stderr)
        sys.exit(1)
