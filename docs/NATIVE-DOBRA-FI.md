# OoT Foundation FI + Dobra

Game branch experimental/rgds64-dobra-fi; renderer experimental/oot-dobra-fi, pinned 52ea092a99063d7984b3c833624611a3431c0cfe; Dobra af65b43132775855fc19c828029c46892c656e38. The renderer composes via the separate Dobra core on the existing graphics owner. It keeps the same SDL BananaOS stacked panel route, two panels and original menu/HUD content. No new map or inventory UI. No RDP coverage experiment, no separate graphics process, no extra GPU readback.

The launcher enables Dobra and FI capability; 20 FPS remains selectable. For a fresh test:
```sh
RGDS_NATIVE_DOBRA=1 RGDS_NATIVE_FI=1 RGDS_NATIVE_FPS=30 RG64_ZC_DECAL_TOLERANCE=resident sh launch-zc.sh
```
Compare at 20/30/60, and at the same FPS with RGDS_NATIVE_DOBRA=0. If the firmware cannot restore the lower panel, the existing overlay fallback is retained. The log [native-dobra] submitted counts accepted composition transactions, not panel flips. [native-fi] and [native-fi-schedule] distinguish canonical tasks, admitted poses and swaps. No stable hardware FPS claim.

The CI produces a ROM-free BananaOS ARM64 renderer package with hashes and Dobra/renderer/donor provenance. The complete local game build still requires the user's original ROM, assets/cart and native audio helper via tools/oot-arm64-build.py. The previous FI executable imports the same versioned DSO ABI; test a copied private package, not the original installation, and never edit or bypass a provenance check to stage an inconsistent official build. For the formal build use the new game and renderer pins together.

### Interactive / FI startup correction

The local ARM64 game was compiled with TARGET_RGDS_NATIVE_AUDIT, and port_main.c subsequently zeroed port_fi_enabled and port_rgds_fps_mode even after the native menu enabled them. The local profile now keeps the explicit native capability; the worker audit still forces canonical. The launcher explicitly requests 60 by default for this experiment; use RGDS_NATIVE_FPS=20 or 30 for A/B, or 0 for the saved preference. The native menu remains selectable in-session. Touch the lower screen to open the menu, then tap its rows or footer. This does not add an inventory/map UI. The new versioned touch symbol requires rebuilding game and renderer together. Logs report export failures and actual intermediate owner draws/swaps; the performance and physical touch remain unverified on RG DS.

### Compact telemetry and frame delivery

The candidate now includes the RGDS64 shared Panfrost/devfreq sampler and a small bitmap HUD. The launcher enables the HUD for this experiment; switch HUD OFF in the native menu, or launch with RGDS_NATIVE_HUD=0. RGDS_NATIVE_HUD=auto respects native-menu.cfg. The upper game panel remains unchanged in the stacked profile. Per-core CPU and system RAM come from procfs; GPU uses device devfreq load when available, otherwise per-process Panfrost engine busy time. GPU ENG means busiest measured engine, not total physical utilization; missing counters stay --. RGDS_NATIVE_PANFROST_PROFILE=0 avoids changing the global profiling setting; the normal default permits an opt-in lease only while the HUD is active and devfreq load is unavailable. RGDS_NATIVE_HUD_LOG=1 logs the source and sampler CPU cost. A forced exit may leave a changed profiling switch; normal shutdown restores it.

Frame delivery uses generation-validated resident snapshots, late canonical priority, a budget informed by measured host composition/swap time, and per-mode frame counters. No changes to game simulation speed. Compare RGDS_NATIVE_FI_DELIVERY=0 versus 1 and RGDS_NATIVE_FI_OPT=0 versus 1 separately, using the same scene and HUD setting. RGDS_NATIVE_PROFILE=1 logs [native-frame-window], [native-frame-mode], [native-fi-admission], [native-fi-reject] and [native-fi-copy] summarize the session. The ROM-free CI includes native SDL/Dobra window tests, Panfrost parser fixtures and ARM64 QEMU timing/sampler tests. QEMU cannot validate the device GPU counters, physical flips or gameplay speed.

For a fresh private full game build, use tools/oot-fidelity-build.py with the same prepared decomp, Miyoo donor, SDK, dependency prefix, ROM, base cart and audio helper used in the previous private build. --reuse-from may reuse verified objects and assets; choose a new output directory. The build wrapper compiles and stages the pinned renderer as part of the build. Do not replace a library in the installed package without verifying provenance.

The final pin includes the standalone host test fix. The clock and telemetry tests compiled and passed locally on x86-64 with warnings treated as errors. The full ARM64 renderer/game link, physical Mali telemetry and gameplay still require the CI and private device build respectively.
