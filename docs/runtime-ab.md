# OoT worker vs in-process renderer: first hardware comparison

The log comparator can be prepared and tested before first boot. Do not
interpret its synthetic fixture as a device benchmark or enable optimization
changes based on it. Use the existing renderer and audio paths as controls.

Capture two private logs from the same save, scene/room and input sequence
with fixed render resolution and the same firmware, 20 FPS target and
profiling options. Use an identical warm-up and exclude startup, pause and
overlay time. In per-log JSON provide:

```json
{
  "backend": "worker",
  "build": "<git SHA or build ID>",
  "log": "worker.log",
  "first_line": 84,
  "last_line": 220,
  "scene": "Kokiri, room 0",
  "input_sequence": "same named sequence in both captures",
  "resolution": "320x240",
  "target_fps": "20",
  "firmware": "BananaOS 0.5.3.6",
  "profile": "canonical, interpolation off, same profiling options"
}
```

Use `in_process` as the candidate backend, with its own build ID, log and
range. Line numbers are inclusive and local to each log. Pick ranges
with at least two snapshots and equal **delta** task counts. For the
baseline, select `[zc] tasks=...`; for the new route, select
`[rgds-native] tasks=...`. Do not compare an unmatched menu or scene.

```sh
python3 tools/oot-runtime-ab.py worker.json in-process.json
python3 tests/oot-runtime-ab.py
```

The result compares tasks, present submissions, readbacks, depth queries
and color sync operations. Counters identify work to investigate; a delta
does not establish milliseconds saved. Do not treat submitted presents
or equivalence of task counts as evidence of equal displayed frames.
For each timed run separately record frame-interval p95/p99 (from actual
timestamped presents, ideally panel evidence), CPU phases, per-engine GPU
counters if available, RSS, audio underruns and observed glitches. Mark
unavailable values as such rather than inferring utilization or pacing
from these logs. Keep logs and any ROM, cart, assets or saves private.

### CPU and memory in the same workload

On the RG DS, after warm-up, get the PIDs of the game and any graphics or
audio helpers from `ps`. Capture the same named gameplay interval as the
selected log lines. Use the same count and interval in both runs; do not
include SSH setup or the launch/menu in the interval. Run one collector per
route, not concurrently:

```sh
# On BananaOS. Supply the PIDs from this session, omitting absent helpers.
sh oot-runtime-proc.sh 21 1 "game:$game_pid" "worker:$worker_pid" "audio:$audio_pid" > worker.proc
sh oot-runtime-proc.sh 21 1 "game:$game_pid" > in-process.proc
```

Include an `audio:PID` on either side if that route still uses a separate
audio process. Copy only the text captures to the reporting computer. Put
`"proc_log": "worker.proc"` and `"proc_log": "in-process.proc"` in the
respective manifests, then run the same comparator command. A missing
helper, restart or partial file should trigger a new capture; don't splice
segments. The script needs only Linux procfs, awk, sleep and getconf.
It does not change governor, affinity, audio or game settings.

The CPU result includes all threads in each explicitly listed process:
`1.0` mean core means one core fully occupied, not 100% of the device.
Memory is peak **sampled RSS per process**; shared mappings can occur in
multiple results so do not add them. Complete overlapping workload windows
and list all process roles before interpreting the CPU comparison. For
benchmarking, repeat in alternating order from the same save under similar
thermal conditions. Neither the process sampler nor workload deltas measure
GPU time, true display frames or frame pacing; keep those as separate
measurements and never substitute software submissions for panel flips.
