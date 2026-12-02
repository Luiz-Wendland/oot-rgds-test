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

