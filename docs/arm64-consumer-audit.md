# ARM64 first-boot consumer audit

The existing cart reports describe the repack at `53b501d`, not a game
linked with the newer `experimental/arm64-runtime` backend. Keep the
validated ARMHF build and saves intact. Do not copy the cart or link
receipt across build profiles without re-establishing their compatibility.
The runtime CI for `b2c20bf` passed its native-local job; this is not
private cart validation or an RG DS boot.

The report has 1,016 packed, 477 retained and **741 unresolved** segments.
No DMA checks were repeated and none of these segments were approved.
The 13 rows labeled Kokiri in the earlier report are Hyrule Field entries
(`spot00`); the table maps Kokiri Forest to `spot04`.

## Observed moved references and their consumers

Addresses are segmented addresses from the report, **not** physical cart
offsets or literals to paste into the runtime. A moved symbol is not by
itself evidence of a stale pointer: linked relocations should follow it.

| Asset | Old → native address | Consumer in the pinned decomp |
| --- | --- | --- |
| `gameplay_keep` fairy skeleton / limb table | `04016EE8 → 04018188` / `04016EB0 → 04018118` | `z_en_elf.c: EnElf_Init` passes symbolic roots to `z_skelanime.c: SkelAnime_Init`; draw walks native limb pointers. |
| `gameplay_keep` fairy animation / frames / joint indices | `04015044 → 04016270`; `04014F90 → 040161B8`; `04014FE8 → 04016210` | `z_skelanime.c: SkelAnime_GetFrameData` reads pointer-width fields and indexes signed frame data with unsigned joint indices. |
| `object_link_child` skeleton / limb table | `0602CF6C → 0602D068` / `0602CF18 → 0602CFC0` | `z_player_lib.c` selects `gLinkChildSkel`; `z_player.c` calls `SkelAnime_InitLink`; `z_skelanime.c: SkelAnime_DrawFlexLod` consumes 8-byte table entries and native LodLimb records. |
| `spot00_scene` collision header | `02008464 → 02008538` | `z_scene.c: Scene_CommandCollisionHeader` and `z_bgcheck.c` consume native collision; the DMA room-table result cannot validate its nested pointers. |
| `spot00_room_0` cullable header / entries | `03000520 → 030005A0` / `0300052C → 030005B8` | `z_scene.c: Scene_CommandRoomShape` and `z_room.c: Room_DrawCullable`. Night DL `03012B20 → 03012FF0` is symbolically referenced in `z_scene_table.c`, despite its name ending in the old offset. |
| `spot04_scene` alternate headers / collision | `02000070 → 020000E0` / `02008918 → 02008A70` | `z_scene.c: Scene_CommandAlternateHeaderList` and collision handler; `z_path.c: Path_GetByIndex` consumes relocated native path arrays. |
| `spot04_room_0` normal header / entries | `03000580 → 03000600` / `0300058C → 03000618` | `z_room.c: Room_DrawNormal`; rooms 1/2 use the same type, not Hyrule's cullable type. |

No exact stale segmented literal for a moved exported symbol was found in
the scanned game C source for these named segments. This scan is not a
search of extracted generated data or an exhaustive proof. Targeted
AArch64 compiles of `z_scene.c`, `z_room.c`, `z_path.c` and
`z_bgcheck.c` passed. The synthetic typedef/record checks discriminate
native and old layouts without using a private ROM. No runtime source
layout bug was established in these consumers; the incorrect scene label
was corrected in the handoff documentation.

## Resume on the computer holding the private repack

Use the existing pass-2 ELF files, without rebuilding the 1,179 asset or
727 game objects and without rerunning the 706-room DMA check:

```sh
python3 tools/oot-arm64-consumer-audit.py /tmp/opencode/oot-arm64/repack-messages
```

The probe follows selected CPU-side skeleton, animation, path and room
shape fields in `link/*.2.elf`. It does not cover all scene/room
commands, recursive graphics references, collisions' nested tables or
every asset loaded on the title/save/Kokiri path. It never edits a coverage
report or grants a layout waiver. After the private cart passes the
required coverage, reuse the matching runtime objects for final link and
stage in a new Ports entry at canonical 20 FPS with interpolation off.
Confirm title, save selection, Kokiri, audio, inventory, transitions,
F+START and clean exit on the RG DS Plus. Do not install this incomplete
report's cart. Do not upload ROM, cart, assets, saves or executables.

## Common release gates for the ports

These are required for a completed port, not claims of existing features.
Start with OoT and SM64. A port without a bootable baseline (including an
asset-only bring-up such as MK64) needs that baseline before its A/B.
Do not migrate unrelated ports while validating OoT's first boot.

1. **Compare before tuning.** Run the same save, scene/input sequence,
   fixed render resolution and presentation target on the existing backend
   and the native backend. Keep OS/firmware, audio and profiling settings
   equal. Compare p95/p99 frame intervals, CPU draw/submit and swap wait,
   GPU counters when available, RSS, readbacks and visible glitches. Record
   dips, not just the average. For in-process OoT, also verify that there
   is no graphics worker, graphics socket or mirrored asset copy.
2. **Optimize measured costs.** Use a control run and one change at a
   time. Remove excess synchronization or readbacks only when the game's
   framebuffer ownership and results stay correct. Do not change Vulkan,
   compiler profile or a working audio backend during first-boot testing.
3. **Restore presentation choices.** Keep each game's simulation and
   mixer cadence stable. Expose its original presentation rate and 30/60
   visual modes where distinct and validated (OoT: 20/30/60; SM64:
   30/60). Use explicit fixed render-resolution presets separately from
   FPS. Do not silently drop resolution or change simulation speed to
   claim a frame target. Validate visual pose isolation, transitions and
   native timing before enabling an interpolated default.
4. **Complete the overlay.** Match the depth of the
   [Miyoo OoT options](https://github.com/cacuracaptors/oot-miyoomini),
   not the OnionOS implementation. F+START, resume/quit, graphics/fixed
   resolution, FPS, performance metrics, audio, controls and remapping
   with reset, slots and save/load confirmations, per-game settings and
   capability-specific options. Use an existing BananaOS-owned panel and
   shared UI code; keep game adapters small.
5. **Save states and fast-forward each get a game adapter.** A state has
   a version, game/ROM/build compatibility, distinct slots, validation
   before live mutations, atomic writes, and a fresh rebuild of SDL/GL
   and audio resources after restore. Test a round trip and keep ordinary
   saves separate. Fast-forward is an explicitly bounded simulation-speed
   increase, separate from interpolation and FPS, with a documented audio
   policy and a return to 1x on release/pause/disconnect. Do not use old
   memory images or unpaced benchmark switches to claim either feature.

## Definitive post-boot optimization roadmap

Prepare and test profiling tools and isolated prototypes before first boot;
see the [A/B capture workflow](https://github.com/Luiz-Wendland/oot-rgds-test/blob/5e7c75db619728fd46f937ec75967a79a929133a/docs/runtime-ab.md).
Do not promote changes or claim hardware improvements until the private
ARM64 OoT build reaches gameplay, has stable audio and returns cleanly
to Ports on the RG DS Plus. Keep the tested
ARMHF/worker and SM64 paths available as controls. Stay on the existing
GLES renderer: no Vulkan, renderer replacement, or speculative technology
switch. The common release gates above (including complete overlay,
fixed-resolution presets, save states, and speed control) still apply.

| Order | Focus | Evidence needed before advancing |
| --- | --- | --- |
| 1 | Stability and reference benchmark | Repeat the same input sequence and scene with matched fixed resolution, presentation target and firmware. Record CPU, GPU counters where valid, RSS, frame intervals, readbacks and visual/audio regressions. Keep reference logs and build IDs. |
| 2 | Unify PCM output | Preserve both game mixers, native rates and timing. Share the pluggable BananaOS output, ring buffering, underrun recovery, pause/resume, shutdown and volume behavior. Keep working speaker and headphone routes, including routing on plug/unplug. A/B against the known-good routes; retire OoT's audio helper only once the integrated route matches stability and quality. |
| 3 | Memory and threads | Measure allocation churn, ownership handoffs, queue latency and lock wait. Share buffer pools or allocator/owner primitives only when profiles justify them and when save/guest layouts and render ownership remain unchanged. |
| 4 | Existing GLES deep optimization | Measure depth readbacks and CPU/GPU waits first. Then test static display-list/geometry reuse, resident texture caching, fewer GLES state changes, shader reuse and buffer lifetime improvements. Preserve framebuffer/depth aliases and data invalidation; isolated scenes plus transitions must stay visually correct. |
| 5 | In-process 30 FPS interpolation | Reuse the applicable interpolation logic without the old graphics IPC, process or asset mirror. Keep OoT simulation and its audio timing at their original cadence. Verify that intermediate images are distinct and match scene transitions and camera cuts. |
| 6 | In-process 60 FPS interpolation | Apply the same acceptance at 60 only if the measured frame budget holds; log fallbacks and keep the baseline mode selectable. SM64 keeps its own game ticks and does not inherit OoT's interpolation. |
| 7 | Cortex-A55 compiler and SIMD experiments | Profile first, then isolate NEON, LTO and PGO changes. Benchmark one change at a time against the same baseline; keep only reproducible improvements without fidelity, stability, size or thermal regressions that outweigh the gain. |
| 8 | Consolidate shared improvements | Share pacing, PCM, allocation and owner primitives, GLES context/panel setup, proven resource-cache mechanisms, metrics, and SDK/toolchain settings. Keep action mappings, assets, mixer, saves and frame interpolation adapters game-specific. Re-run both ports after changing common code. |

The presentation budgets are **50.00 ms at 20 FPS**, **33.33 ms at 30 FPS**
and **16.67 ms at 60 FPS**. These are targets, not measurements. OoT
simulation stays at 20 Hz in normal play independently of interpolation;
a separately enabled fast-forward mode is a different feature. Headroom,
cache wins and readback costs are hypotheses until measured on the RG DS.
