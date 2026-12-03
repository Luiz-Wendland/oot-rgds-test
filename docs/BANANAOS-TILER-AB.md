# RG DS Plus: BananaOS 0.5.3.6 vs 0.6.0

The [0.6.0 release](https://github.com/JorreFog/BananaLinux/releases/tag/v0.6.0) backports Mesa 25.2's [tiler hierarchy fix](https://github.com/JorreFog/BananaLinux/blob/v0.6.0/buildroot/package/mesa3d-panfrost/0002-panfrost-spread-the-tiler-hierarchy-levels.patch) onto Mesa 25.0.7. Both versions can report Mesa 25.0.7; compare actual mapped libraries/hashes. Firmware also changes audio and other components, so this is a firmware A/B, not proof of the isolated patch's causal effect.

## A. Same binary first (no build)
Use the exact private noon-warp game/renderer package from [issue #6](https://github.com/Luiz-Wendland/oot-rgds-test/issues/6#issuecomment-7358177640) if available (d0c2799 + local 7002238 noon patch / 6986577). The earlier 34.69 mean host FPS was a single historical Replay run, not a substitute for an A arm. If that package is gone, use one identical newer package on both systems and state the changed baseline. The warp flag selects Kokiri, not the noon clock; only the previously pinned noon build guarantees that initial time. Do not replace its renderer or launcher to run this test.

Copy the collector to the device and run in the same launch/DRM ownership setup as the earlier successful physical test. Use a **private isolated test package**, containing options.txt with fixed_resolution=1, max_resolution=320, retro_filter=0, original textures, native library, panel helper, cart, game and launcher. Do not use the production save folder. No controls/menu interactions during timed trials. Keep brightness, power/charging condition and ambient temperature comparable; allow cooling after updates. Do not launch EasyCast/EasyPSP between runs. Do not modify GPU clocks or force another driver.

```sh
sh oot-bananaos-ab.sh /path/to/private-noon-package /path/to/tiler-ab-results
```

The script detects the actual firmware from /etc/banana/version and Plus board from /etc/banana/board. Warmup: 15 s each at 20/60, then three 45 s runs each interleaved. Fresh copies of the original config and test save state for each trial; no production data modified. It collects full session logs, actual mapped EGL/GLES/SDL/driver library hashes, temperature/frequencies and kernel information. Files with private cart fingerprints must stay private. It does not capture pixels or enable GPU timers in the cadence tests.

Use the OS's Settings > System > Updates > Previous version to switch to the prior system slot, if present; use its normal update UI, not manual driver swapping. Run the same command with the unchanged source and results directory on both versions. Each version writes a distinct output folder. Back up data and confirm the prior slot really is 0.5.3.6; don't downgrade if no safe previous slot exists. If only 0.6.0 is available, report that run and historical 34.69 separately; do not label it a controlled A/B.

On PC:
```sh
python3 tools/oot-bananaos-ab.py /path/to/tiler-ab-results
```

The parser rejects different input hashes, invalid scenes, settings and incomplete trials; compare per-run window mean/median/minimum, ratio of windows at >=58 FPS, canonical/interpolated counts and worst reported interval. Host presents are not physical flips and window maxima are not p99 or 1% lows. Review temperature/clock and runtime library hashes; a requested Dobra mode is not proof of two physical panel flips. Confirm both displays, touch and speaker separately.

## B. SDK compatibility (separate experiment)
The pinned RGDS64 SDK revision supports 0.5.3.6 and 0.6.0 using release-specific rootfs libraries, the same Bootlin AArch64 toolchain and 25.0.7 Mesa/2.32.10 SDL headers. Build each with a fresh SDK directory, then matching renderer/game packages; do not cross-link releases. Equivalent SDKs prepared in different host paths are accepted only if their pinned archive identities match, the published provenance digest is valid, and recorded firmware graphics DSO hashes match the link rootfs. Run the ROM-free CI matrix and QEMU loader checks before testing a privately rebuilt game. Compare those builds separately after measuring A; QEMU/llvmpipe cannot prove Mali speed.

## C. Tiler isolation
Use the same private OOTCAP1 files from issue #7 and the same offline ARM64 replay binary on both firmware releases. For pixel comparison use `--captured-depth keep` with resident decals (single replay). For performance use separate `--resident 100` and/or `--repeat 100` invocations; the current CLI does not accept `--captured-depth` with repeat modes. Do not treat these timing paths as the exact captured-depth fidelity experiment. Compare each mode only with itself across releases. Retain the validated image and timing output; no changes to guest capture files. A separate diagnostic run can enable RG64_GPU_TIMERS=1 and RG64_RENDERER_METRICS=1 if supported; query results are not physical FPS, and instrumentation may change cadence. The full-firmware comparison is not a single-variable driver patch test. No foreign Mesa install, rootfs mutation or Vulkan is required.

Status: source/API/log format audit completed; the collector/parser, release SDK extraction, CI and physical A/B still need execution. No measured 0.6.0 FPS result yet.
