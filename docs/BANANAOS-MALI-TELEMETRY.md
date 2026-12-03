# Supplementary Mali telemetry without rebuilding the reference

For the historical noon-warp package (game d0c2799 + local 7002238, RGDS64 6986577), keep the original A/B logs and executable. The existing HUD samples once a second. In that revision rgds_gpu_sample reads global devfreq load first and only reads per-client engine counters as a fallback; the old log's panfrost_engine_max is not whole-device load.

The new standalone collector is **opt-in and read-only**. Run it for the same duration as the game process from the existing physical test harness, not as a replacement for the launcher:

    python3 oot-bananaos-telemetry.py --pid "$GAME_PID" --seconds 45 --out /path/to/private-run/mali.jsonl

Use the actual PID after the launcher execs oot-zc. No rebuild, rootfs writes, profiling changes, clock override, GPU context or screenshot is required. The script refuses to overwrite output, checks process identity, records monotonic nanoseconds, sample duration, raw Panfrost engine times/cycles/frequencies/memory fields (when exposed), per-core CPU ticks, process CPU/RSS, system RAM, thermals, CPU/GPU frequency/governor, battery and profiling availability. Missing entries remain null or absent. It deduplicates DRM clients, not GPU engines. Scope is the game process, not all processes. Data stays private. Use the same collection setup for both arms of any comparison; first do the original A/B without extra observer if reproducing the historical setup strictly. Python3 is selected in the 0.6.0 Buildroot config; availability and cost must still be checked on the device. Sample timestamps use the same clock domain as the existing telemetry log; frame windows in the old build do not have individual presentation timestamps, so do not invent per-frame alignment.

The default observer does NOT read devfreq/load in parallel with the game HUD. In a separate diagnostic without another load reader, --read-global-load preserves the raw value of an existing node, if present; do not interpret arbitrary vendor formats as a percentage without checking ABI/driver. No node means unavailable, not zero. If the original game selects global devfreq load and does not enable Panfrost profiling, per-client engine/cycle counters may be absent; the observer never turns profiling on.

## Real whole-device activity

The 0.6.0 defconfig selects Linux v7.2.7 and Panfrost. The upstream driver tracks device-wide job-busy intervals in panfrost_devfreq_get_dev_status, which resets its accumulated busy/idle interval on each call. The kernel's devfreq_monitor trace event can expose the last governor sample, but only if the actual kernel supports/enables tracing and updates status; the checked-in kernel config has CONFIG_FTRACE disabled, and BananaOS performance mode can select the performance GPU governor rather than simple_ondemand. Do not switch governors, enable tracing or call status repeatedly in the controlled A/B.

For a separate deeper profiling experiment the Mali-G52's documented GPU_ACTIVE hardware counter is the preferred device-wide workload activity metric, not shader saturation. Mesa's Panfrost performance-counter backend and kernel PANFROST_PERFCNT_ENABLE/DUMP are candidate interfaces. The kernel reserves performance-counter ownership and holds a runtime-PM reference during profiling; measure overhead and availability, counter layout, clocks and wraps before reporting percentages. Use GPU_ACTIVE cycles over integrated available clock cycles only with a validated denominator (constant verified clock is the simplest diagnostic case). Tiler/shader/memory counters are independent diagnostic metrics. This collector does not enable or decode hardware counters, claim global utilization from a sum/max of engines, or measure physical display flips.

Sources:
- https://github.com/JorreFog/BananaLinux/blob/v0.6.0/buildroot/configs/banana_rgds_plus_defconfig
- https://github.com/JorreFog/BananaLinux/blob/v0.6.0/system/rootfs/usr/bin/banana-perf
- https://github.com/gregkh/linux/blob/v7.2.7/drivers/gpu/drm/panfrost/panfrost_devfreq.c
- https://github.com/gregkh/linux/blob/v7.2.7/drivers/gpu/drm/panfrost/panfrost_drv.c
- https://github.com/gregkh/linux/blob/v7.2.7/drivers/gpu/drm/panfrost/panfrost_perfcnt.c
- https://arm-software.github.io/libGPUCounters/mali-g52_counter_reference.html

Status: source audit and collector implementation; ROM-free parser regression added, physical execution and overhead measurement pending. The reference game and existing firmware A/B launcher are unchanged.
