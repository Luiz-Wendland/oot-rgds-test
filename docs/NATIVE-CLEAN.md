# Native-clean ARM64

New line from upstream oot-miyoomini 2a7f3799fc56d76db6587f0770b2585de25bf8a5.
LP64 and the direct native platform are selectively carried forward from
f8d5a2f181c2e8105fbff5594507fd54a4d60b46. This is not a new decomp or a
claim of hardware success.

The first baseline uses the existing pinned in-process GLES renderer at
20 Hz. No graphic worker, socket, memory mirror or alternate renderer is
introduced. The old software/ARM32 release and diagnostic branches remain
available for reference. Preserve the original game, translations and
enhancement sources; do not claim feature parity or enable legacy states
without ABI verification.

The clean asset contract validates byte-only Navi hint commands against
the original reference bytes and the converted cart. Sixteen exact opaque
or unsupported segments remain explicitly deferred in diagnostic builds,
not approved. Structural, relocation, matrix, cart CRC, source provenance,
loader and renderer gates remain unchanged. No blanket layout approval.
Unexpected inventory stops the build. The normal release gate stays strict.

Build via the private pinned recipe in RGDS64. Local incremental builds can
pass --reuse-asset-inputs and --reuse-game-inputs to the existing driver.
--reuse-cart accepts a prior private native-cart directory only when all
validated asset bytes, the base cart, reference, linker, packer, wire
contract and gIdentityMtx match. Otherwise it repacks; corrupt matching
caches are rejected. All outputs remain private.

## Fidelity candidate build (local)

This experimental RGDS64-next branch pins RGDS64
[4b5181c](https://github.com/Luiz-Wendland/rgds64/commit/4b5181ca72fb981700c80e60114ca3310befc23f).
It corrects the depth units passed to GLES and clears stale fog range when
the display list loads different microcode. Lateral clipping now preserves
the fog stored in vertices rather than applying the new range to old vertices.
It also supports an opt-in
single-task `RGDS_NATIVE_PROBE=TASK:X,Y` for the live GPU state. Leave it
unset during normal gameplay, performance measurement and visual acceptance.
The probe does not dump guest RAM or replace a real scene comparison.
It is not proof that the reported shadows, paths or fog are fixed on device.
Do not replace an existing installation or reuse its save for first-boot
experiments. The captured-depth comparison is a separate replay-only
instrument, not a gameplay option.
It preserves the in-process ABI and both physical panels. The previous
native-clean branch is the baseline. Build the complete Zelda package with
`tools/oot-fidelity-build.py` (not just the RGDS64 library):

```sh
python3 tools/oot-fidelity-build.py \
  --oot /path/to/prepared/zeldaret-oot \
  --renderer-source /path/to/pinned/rgds64 \
  --miyoo /path/to/pinned/oot-miyoomini \
  --sdk /path/to/banana-sdk --deps /path/to/deps \
  --rom /private/usa-rev1.z64 --base-cart /private/base.cart \
  --audio /private/rgds-audio-bridge \
  --out /private/new-fidelity-build \
  --reuse-from /private/previous-native-clean-build
```

Use actual existing paths from the previous build. Omit `--reuse-from` if
its object/cart reports are absent. It must point to the build root, not
an installed port. The wrapper builds the pinned library in a sibling
`new-fidelity-build-renderer` directory, then performs private preflight,
incremental game/asset compilation, exact cart reuse or regeneration, link,
stage and package verification. It accepts `--local-package` for an
existing verified package of this exact renderer revision. Outputs stay
local and private. Do not bypass a provenance mismatch. Stage output:
`new-fidelity-build/ZeldaOoT-ZC-ARM64-diagnostic-local`.

Preserve the previous installation and saves. Use the unchanged dual-panel
launcher, 320x240 internal, 20 Hz, no interpolation. A/B the new renderer
with corrections off, then RG64_OOT_RESTORE_DEPTH=1 and
RG64_OOT_OPAQUE_BLEND=1 separately; profile separately with
RGDS_NATIVE_PROFILE=1. Existing layout reviews are still diagnostic-only.
For the first RGDS64-next comparison, leave both of those overrides and
the probe off. Keep the same build, isolated save and route, and start the
game separately with `RG64_ZC_DECAL_TOLERANCE` unset, `1`, then `resident`.
The new read-only depth path is disabled by default. Confirm
`decal_experiment=5` in the candidate's boot log. Use the same 320×240
/ 20 Hz configuration on both panels. Compare the Hyrule trail, Link/tree
shadows, foreground occlusion and Kakariko fog, with frame times captured
in separate performance runs; see the
[RGDS64-next notes](https://github.com/Luiz-Wendland/rgds64/blob/4b5181ca72fb981700c80e60114ca3310befc23f/docs/RGDS64-NEXT.md).
Do not advertise a certified release or a visual fix until tested on device.

## Roadmap and gates

### Phase 1 — minimal playable baseline

Only the pinned AArch64 runtime, direct GLES renderer, 320x240 internal
resolution, original 20 Hz simulation and presentation target, basic
controller input, existing audio path, isolated SRAM and clean exit.
Interpolation, resolution switching and legacy save states stay disabled.
Full private link and package verification are prerequisites, not gameplay
evidence. On the RG DS Plus, verify title, new game, Kokiri Forest, movement,
combat, JPEG interiors, room transitions, audio, SRAM round trip and return
to Ports. Preserve this exact working revision and package identity as the
comparison baseline. No Phase 2 runtime changes until the device gate passes.

### Phase 2 — core playability and presentation, dual-panel platform

Scope and order (separate reviewable commits; preserve the Phase 1 package):

| Step | Deliverable | Acceptance |
| --- | --- | --- |
| 2.1 | Miyoo-style performance overlay | Reuse the donor font/visual layout and counters where suitable. Display actual completed presentation rate, simulation rate, internal resolution and frame time; distinguish swaps from panel flips. Show optional CPU/GPU data only when supported. No GPU readback or per-frame filesystem polling for telemetry. Toggle on/off; measure overhead. |
| 2.2 | Shared SM64 pause menu | Reuse RGDS64 common menu, drawing, SDL input and layout, with OoT-specific options. F+START opens/closes; F alone never exits. Pause simulation/audio, release held input on resume, persist options, confirm exit. Preserve the dual-panel platform and current companion menu. Gameplay overlay stays on the top panel; no new game-specific lower-panel UI yet. |
| 2.3 | Four fixed 4:3 internal resolutions | Exactly 320x240, 480x360, 640x480, 1024x768. Default 320x240. Remove 800x600 from the old five-preset selector; no dynamic-resolution controller in this phase. Change safely at a frame boundary; verify actual render target, HUD, JPEG/S2DEX, pause background, depth, transitions and 4:3 output in all four modes. Reject unsupported values. |
| 2.4 | 20/30/60 FPS presentation modes | Default 20. Reuse donor frame interpolation and the existing native RGDS64 path, with shared SM64 presentation-clock primitives where compatible. Preserve original 20 Hz game logic at normal speed. Reset history on pause, camera cuts, warps and state loads; compare frame pacing and correctness against baseline. Advertise target modes, not unmeasured stable FPS. |
| 2.5 | Native save states | Port the donor 10 slots and quick slot, thumbnails, save/load actions and atomic writes into an isolated ARM64 format. Validate build/cart/layout identity and reject incompatible or corrupt states before mutating live game memory. Coordinate simulation, DMA/audio and renderer ownership; reconstruct host GPU resources instead of serializing live handles; invalidate interpolation history after load. No ARM32 OSS3 compatibility claim. Test save/load, restart, scene changes, menus, audio, failure recovery and independent SRAM. |
| 2.6 | Fast-forward | Gameplay speed toggle, initially normal/2x, not faster dialog text or the 60 FPS setting. Advance original fixed-size simulation ticks with a separate speed multiplier; bound scheduling, avoid audio queue growth (mute during fast-forward if needed), restore normal pacing/audio on release or toggle, and reset interpolation history. Use a configurable nonconflicting shortcut; disable while paused, saving or loading. Test cutscenes, combat, transitions and return to normal speed. |

All Phase 2 functionality is proposed scope, not a claim of implementation
or hardware support. The old donor state serializer is deliberately disabled
on the native ABI; implement and validate the native format before exposing
save/load actions. Keep the original SRAM save path intact.

Test the same title, forest, field, fixed-camera JPEG interior and pause/room
transition sequence at each supported resolution and presentation mode.
Record logic rate, completed presentation rate, p95/max frame interval,
audio underruns and visual defects, including overlay on/off. Test state
round trips and fast-forward independently before combining features.
Keep 20 FPS/320x240 as a selectable regression baseline. Feature parity and
performance claims require hardware evidence, not just successful CI.

### Phase 3 — RG DS-specific polish and donor feature parity

Only after Phase 2 acceptance: extend the existing dual-panel platform
with game-specific lower-panel map, inventory and touch controls, translations including pt-BR,
and the broader Miyoo enhancements/fixes/options not needed for baseline
playability. Preserve optional behavior and original gameplay defaults where
appropriate. No new game-specific lower-panel feature or broad enhancement migration
blocks Phase 1 or Phase 2. Both physical panels remain supported. Review the donor inventory and test each enabled feature.

The first CI run must not be described as gameplay. Never weaken renderer,
ABI, cart identity or asset structural checks to pass a phase.
