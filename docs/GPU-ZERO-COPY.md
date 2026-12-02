# Experimental resident GPU bridge (ARM32 -> AArch64)

**Not a validated game release.** Keep the installed software-rendered game unchanged. The original ARM32 game and saves remain separate. This experiment uses RGDS64 commit `22f63210bf2efa105d97b7dbe571715afad348ae`.

## Design

- Shared memfd-backed 4 MiB game RAM, at the guest addresses in both processes.
- Ordered graphics tasks, persistent RDP/TMEM and GPU color/depth targets, VI mailbox, one SDL/GBM owner.
- No per-task game RAM snapshot and no normal-frame color readback or ARM32 pixel conversion.
- Static ELF data outside shared RAM is mirrored at startup and changed writable pages are refreshed. Explicit CPU framebuffer synchronization and depth samples remain exceptions. SDL/GBM internal copies are not ruled out until physical testing.
- Original ARM32 game ABI and audio/controls. Initially 320x240, no frame interpolation or old CPU framebuffer options menu. F+START exits; save states are disabled, SRAM is isolated in saves-zc.
- No silent software fallback after GPU failure. Unsupported targets/aliases and incomplete RDP coverage must be diagnosed.

## One consolidated local build

Use a fresh output directory and the same known-good decomp, ARM32 toolchain, symbol map and DRM/audio dependency prefix as the existing software build. Keep ROM-derived data local. Check out the renderer at the exact pinned commit above. The wrapper uses ROOT, OOT, OUT, TC, RGDS_DEPS, RGDS64_SOURCE, and the existing optional SYMDIR / RGDS_AUDIO_CC settings. Optional RGDS_ZC_SWAPMAP may point to the matching existing ARM32 swapmap. Run:

```sh
sh tools/oot-zc-build.sh
sh tools/oot-zc-stage.sh "$OUT" /path/to/rgds64-oot-zc /path/to/rgds-audio-bridge /new/ZeldaOoT-ZC-test
```

Use "-" for the optional audio helper only if unnecessary. Provide a separate local ROM or valid cart. Launch the new entry via BananaOS official Ports launcher, not while banana-ui owns the display. Do not copy over an installed game. The wrapper is opt-in and does not change normal ARM32 builds.

## Batch validation after compilation

1. Run native synthetic shared-memory and SDL tests, then ARM32 synthetic client against the AArch64 helper on BananaOS. Check zero ordinary frame readbacks and shared RAM snapshots, coherent explicit color/depth synchronization and shutdown.
2. Boot the isolated real game; record title screen, menu, Hyrule and transition gameplay, pause, depth-dependent effects, audio, VI pacing and return to menu. Save-state features are not supported yet.
3. Collect zc-session.log and compare task / presentation / readback / static-copy counters and time. Fix reported defects in the next batch. Do not claim gameplay FPS or end-to-end display zero-copy from synthetic tests.


## Recovered local environment: preflight before the first game build

The already approved renderer artifact is **15555731520** from run
46776905147, commit `22f6321`. The physical bridge tests in RGDS64 issue #2
passed; do not recompile the worker or repeat synthetic tests as the next
milestone. Recover inputs in a private workspace, e.g.
`/tmp/opencode/rgds64-zc/prerequisites/`. Exact subdirectory names depend on
what the local agent recovered.

Set the existing absolute `ROOT`, `OOT`, `OUT`, `TC`, `RGDS_DEPS` and
`RGDS64_SOURCE` variables. Set `RGDS_ZC_SWAPMAP` and `RGDS_ZC_CART` to the
existing compatible local files (do not modify them). Optionally set
`RGDS_ZC_WORKER` and `RGDS_ZC_AUDIO` to check their AArch64 ELF headers.
Keep `SYMDIR` if the previous build used a legacy symbol map.

```sh
sh tools/oot-zc-build.sh --check-only
```

This runs one small **compile/link-only** ARMHF probe, not a game or worker
build. It checks the private prefix for the exact headers/archives used by
the game, including the availability of `memfd_create`, and checks the
reference MIPS objects, linked ELF/symbol table, audio objects and swapmap/
cart pairing. A Git revision alone does not prove the generated reference
objects are complete. If the reference build is missing, use the pinned
`zeldaret/oot` checkout, its `requirements.txt`/private Python environment,
MIPS binutils, and the user's original NTSC 1.1 ROM at
`baseroms/ntsc-1.1/baserom.z64`:

```sh
cd "$OOT"
make setup VERSION=ntsc-1.1
make VERSION=ntsc-1.1 -j"$(nproc)"
```

A cart trailer matching the swapmap does not replace the original ROM or
the reference ELF and objects. Do not copy the first 32 MiB of the modified
cart and assume it is a valid original ROM. If the static ARMHF dependency
prefix is missing, recover or cross-build libdrm and ALSA using the same
Bootlin ARMHF toolchain into a separate private prefix (not the device's
AArch64 libraries). The link probe must pass before the full game build.
Do not install host packages or change the device firmware to satisfy
these inputs.

Once preflight passes, run `sh tools/oot-zc-build.sh` once. The wrapper now
passes an explicit private report path, records the driver's return code
and link status, and retains all source diagnostics in `OUT`. It does not
build the already available audio helper. For staging, independently
copy the verified cart into the new session (never link it to the live
game), verify the worker hash against the approved artifact, and reuse the
existing AArch64 audio helper. No ROM-derived artifacts should leave the
local environment.


## Live follow-up: S2DEX, pause and ARMHF source gate

The next experimental worker is pinned to `b257e064b108f7d0617fa7a419c5d175876db74d`; download the
matching BananaOS diagnostic artifact after its CI passes. The staging
script verifies the renderer commit stamp and SHA-256. The earlier
`22f6321` remains a reference, not the worker for the new pause commands.

The game now tries the native ARM64 audio helper before static ARM32 ALSA
when no explicit output device is requested, with a device ALSA config
path instead of the host build path. Audible output still needs testing.
The 320x240 pause/transition background uses explicit resident GPU copy
commands. Exact pause coverage is approximated: the destructive coverage
pass and CPU AA filter are bypassed only for that path. Set
`RGDS_ZC_PAUSE_FAST=0` for diagnostics; player preview and other unusual
targets still need validation.

The two mutable game sections are page-isolated by the experimental link
script and audited after linking. `RGDS_ZC_SHARE_STATICS=1` opts into
migration to the same memfd before game threads start. First run with
this off, then test a separate session with it on, comparing scanned
bytes, copied bytes and timing. Ordinary private mirror remains the
fallback at launch only; no silent fallback after a live task fails.
`RG64_ZC_PROFILE=1` (default in the new launcher) logs bounded stage
histograms. They measure host time, not GPU duration or confirmed flips.

The new ARMHF CI compiles the actual platform/bridge and changed
PreRender/z_play units from public source, performs a partial link and
checks static DRM/ALSA/memfd linkage and isolated section layout. **It
cannot produce the playable full game without the private NTSC 1.1
reference objects and assets.** It uses a generic cross compiler for
source diagnostics, not the recovered local Bootlin toolchain. Only
ROM-free reports are uploaded. Keep the complete game build local with
`tools/oot-zc-build.sh`, exactly once per validated batch. No private
ROM/cart/assets/saves should be added to public CI.

Next milestone: title/menu -> enter gameplay -> movement -> audio ->
pause -> transition -> clean exit, with the matching new worker and
private ARM32 game. Do not repeat the old synthetic device matrix.

ARMHF CI dependency fix: Debian Bookworm's `libasound2-dev:armhf` does not
ship `libasound.a`. The CI prepares an isolated prefix from the package
headers and, when needed, cross-builds the static ALSA archive from the
matching authenticated Debian source version. Both archives are checked
for ARM ELF members before compilation. The real game's Bootlin/private
build prerequisites remain unchanged.

## Live follow-up 2 — isolated player portrait and VI diagnostics

Use the matching worker from renderer commit `85f90a9ac30e64b6343f7551324050ab7d550cf0` (protocol v2).
The new game must be rebuilt once locally with its existing private
reference objects and assets; do not mix the older protocol v1 worker.
The artifact checksum/commit checks remain mandatory. The ROM-free
ARMHF CI now includes the changed player and pause source units.

The prior physical log reports an unsupported fill after 2079 tasks.
It does not record the exact rejected target. The pinned source proves
that the equipment portrait uses a separate 64x112 color/depth pair
inside the main framebuffer. This batch isolates that lifetime with
explicit tags, restores the main color/depth and scissor, and exports
only the 14 KiB portrait texture when the game requests it. The old
coverage and CPU anti-alias pass for the portrait is deliberately
bypassed; this is not pixel-accurate coverage emulation. Unknown target
shapes/formats remain explicit failures with richer diagnostics.

Use `RG64_ZC_TRACE=1` (default for the staged diagnostic session),
`RG64_ZC_PROFILE=1`, `RGDS_ZC_PAUSE_FAST=1`, and keep
`RGDS_ZC_SHARE_STATICS=0` for the first comparable run. The worker
records requested and delivered VI task/generation, invalidations,
small-target activity and swap ordering, including a bounded tail on
failure. A separate trace-off run is needed for unbiased timings.

Record scene labels and a monotonic timestamp or short locally held
video of the first visible flicker. Verify title -> file selection ->
world movement -> pause/Link portrait -> return to world -> transition.
A deferred unknown VI target is not a successful swap. Do not interpret
worker host task times as game FPS. Record depth known-far hits,
actual renderer readbacks and static changed pages; only after the
first comparable session passes try `RGDS_ZC_SHARE_STATICS=1` in a
separate installation. Keep raw logs, ROM/cart/assets and saves local.

## Additional game-side ownership fixes (same renderer pin)

`Room_DecodeJpeg` previously used the N64 Z-buffer as CPU scratch for
pre-rendered rooms. The zero-copy branch now waits for outstanding graphics
work, uses a separate private 153600-byte CPU allocation, copies the result
into the original room texture and explicitly invalidates that written
range. The original JPEG RSP work buffer and decoder are retained. The
new scratch is not a GPU address or a new part of the shared guest heap.
The zero-copy graphics idle barrier no longer honors OOT_SEM_ESPERA or
returns on its old 300ms timeout; it aborts on a bounded ownership failure
rather than allowing CPU writes while a worker task may still be reading.
The renderer RPC's own timeout remains in effect. These changes are game
side only; no new renderer is required.

`[zc-scene]` marks scene/room/pause transitions in CLOCK_MONOTONIC time,
with game frame and submitted task count, for correlation with the worker
VI history. The launcher rotates previous private session logs before each
run and staging rechecks the game and swapmap hashes against provenance.

The ROM-free CI of the previous commit failed on the generated
`icon_item_gameover_static.h` header, not on the portrait commands. The CI
now compiles the exact patched setup/process function excerpt using the
original public headers, plus the full modified player, play, room and
PreRender translation units. No fake ROM header or asset is generated.
The whole kaleido overlay still has to compile in the private full build.
Actual compiler errors are now printed in CI before the report upload.

## Follow-up 3: graphics, batched depth and live lower-panel HUD

Matching renderer pin: `565823b7d63ac5e55ea3e0ca2607fb42865521c6`, protocol v3. Rebuild the game
once with the existing local NTSC 1.1 inputs; do not mix protocol v2.
The original point-light callback now gathers up to 32 projected
screen coordinates, submits one exact depth batch, and preserves the
original visibility comparison/tolerance. The sun callback returns an
occluded value for an out-of-range coordinate. Scalar A/B:
`RGDS_ZC_DEPTH_BATCH=0`. CI compiles the genuine patched light callback
excerpt without the unrelated generated fairy-model header.

The staged launcher defaults to the independent lower-panel diagnostics
HUD (system/game/worker CPU, GPU counter source/frequency, RAM/RSS,
task/readback/static/swap stats), and 1 Hz logging. Missing kernel
metrics display N/A. `RG64_ZC_OVERLAY=0 RG64_ZC_TRACE=0` disables those
measurement overheads for a baseline. Capture is opt-in:
`RG64_ZC_CAPTURE=1` creates a private tmpfs directory and logs it.
Set `RG64_ZC_CAPTURE_AT=400,800` or touch the directory's empty
`request` file from SSH to capture paired GPU/pre-swap top images.
At most eight pairs per run; no uploads, no game data redistribution.
See RGDS64 docs/LIVE-BRIDGE.md for independent raster, decal, swap,
GPU-completion and BananaOS fallback comparisons. Keep shared statics
off for first visual reproduction; toggle only in a separate session.
The physical panel and sound still need verification. ARM64 game
bring-up remains a separate non-playable branch, never a substitute
for this proven mixed-ABI session.

## Post-diagnostic #4 (renderer 0a4507b)

The HUD opts into Panfrost job profiling when enabled. Set
`RG64_ZC_PANFROST_PROFILE=0` to disable it. Unavailable or unsupported kernel
counters remain N/A. A driver setting changed by the worker is restored on
normal cleanup, not guaranteed after a forced kill.

For one selected graphics task in a **separate test installation**, set
`RGDS_ZC_FI_TASK=NUMBER` before invoking launch-zc.sh. The launcher creates a
private temporary directory. If two valid donor frame records exist and the
frame is not a cut, the game writes step1.fi and step2.fi before submitting its
normal display list; the matching worker writes frame.cap before decoding that
same task. The replay executable can render baseline and two intermediates:

```sh
rgds64-oot-replay frame.cap baseline.ppm
rgds64-oot-replay --interpolation step1.fi frame.cap step1.ppm
rgds64-oot-replay --interpolation step2.fi frame.cap step2.ppm
```

Use a full-redraw gameplay task; this snapshot does not contain prior GPU
resident color/depth targets. All outputs may contain private game data;
keep local and delete after analysis. Never upload the snapshot or sidecars.
Normal gameplay still runs at 20 Hz; no extra live rendering or swaps yet.

## Protocol v4 — live FPS menu (experimental)

F alone is a modifier and does not exit. F+START opens/closes the GPU options
panel on the upper display; START and B close/cancel, and a used chord's START
is consumed until release. D-pad selects FPS or Quit, left/right/A changes
20/30/60, and only two distinct A presses on Quit request a normal exit.
The lower diagnostics panel remains available. Game input is neutral while
the menu is open (the game simulation is not frozen by this menu).
FPS mode persists in options.txt when the menu closes. The first frame after
a mode change or camera cut is canonical. Mode 20 is the default; 30 and 60
are experimental targets, not measured panel FPS. Worker can drop extra
passes in difficult scenes. RG64_ZC_DISABLE_FI=1 forces 20 for recovery.

Use the exact v4 renderer pin 4a051de2ea8c2f2264a80e2593277300a9862b10. Old v3 workers are incompatible.
The original 20 Hz gameplay simulation and normal depth/color CPU ownership
are preserved. No savestates are enabled; normal SRAM saves are unchanged.
