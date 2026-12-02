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

