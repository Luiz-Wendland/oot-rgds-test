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

### Phase 2 — core playability and presentation, single panel

Scope and order (separate reviewable commits; preserve the Phase 1 package):

| Step | Deliverable | Acceptance |
| --- | --- | --- |
| 2.1 | Miyoo-style performance overlay | Reuse the donor font/visual layout and counters where suitable. Display actual completed presentation rate, simulation rate, internal resolution and frame time; distinguish swaps from panel flips. Show optional CPU/GPU data only when supported. No GPU readback or per-frame filesystem polling for telemetry. Toggle on/off; measure overhead. |
| 2.2 | Shared SM64 pause menu | Reuse RGDS64 common menu, drawing, SDL input and layout, with OoT-specific options. F+START opens/closes; F alone never exits. Pause simulation/audio, release held input on resume, persist options, confirm exit. Both game and overlay/menu stay on the top panel; no second-panel handoff. |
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

Only after Phase 2 acceptance: integrate the second panel (map, inventory
or companion menu after defining layout), translations including pt-BR,
and the broader Miyoo enhancements/fixes/options not needed for baseline
playability. Preserve optional behavior and original gameplay defaults where
appropriate. No second-panel feature or broad enhancement migration blocks
Phase 1 or Phase 2. Review the donor inventory and test each enabled feature.

The first CI run must not be described as gameplay. Never weaken renderer,
ABI, cart identity or asset structural checks to pass a phase.
