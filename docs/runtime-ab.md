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
