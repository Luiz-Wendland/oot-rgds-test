# Experimental AArch64 + RGDS64 runtime

This branch starts from the working ARM32 port at fea05984. Main is the
reference; do not replace its installed executable or copy its save states
into this experiment. The target is a **native AArch64 game**, not a second
ARM32 build and not a renamed replay.

## Confirmed graphics/platform foundation

[RGDS64 issue #2 — GBM result](https://github.com/Luiz-Wendland/rgds64/issues/2#issuecomment-7329599601):
the pinned renderer [68eaaee](https://github.com/Luiz-Wendland/rgds64/commit/68eaaee051847374bee4023ab232bec9ba291eb)
passed 600-frame synthetic and six-scene presentation workloads through
BananaOS SDL offscreen/GBM. Mixed replay averaged 27.85 ms/frame, not
gameplay FPS. Use the official Ports launcher and the patched SDL path
(`SDL_VIDEODRIVER=offscreen SDL_BANANA_PANELS=stack`); use the top
1024x768 region of the observed 1024x1536 drawable, after verifying actual
dimensions. KMSDRM first-swap failure and direct visual observation remain open.

## Implemented first bring-up gates

- LP64-only corrections in a disposable generated header tree: fixed-width
  N64 scalar types and graphics records, native C size_t and pointer limits.
  The ROM-free probe checks Gfx, Vtx, Mtx, Acmd, TexRect, controller data,
  and reports native OSTask layout. It rejects unpatched LP64 headers.
  The initial CI (46772329361) exposed a remaining Gfx size regression:
  Gnoop's pointer-bearing value union expanded under LP64. Its callback,
  string and address views are now fixed-width guest words, with explicit
  size and offset guards. Debug consumers must resolve guest addresses
  rather than dereference those words directly. Static pointer relocations
  remain a separate compile/link gate.
- ELF32/ELF64 reader support for sections, symbols and relocations used by
  overlay metadata generation. ELF32 MIPS asset input remains supported.
  This does not make the 32-bit asset conversion recipe an LP64 recipe.
- Isolated compile-only runner for all game units selected from the
  original reference build plus the HLE/software platform. Every unit
  emits a local compiler log and the report groups first errors. No
  executable is linked or deployed yet.
- One ROM-free GitHub Actions run for the branch batch; no ROM, extracted
  assets, object files or copyrighted game data uploaded to Actions.

## Local first build

Reuse the existing local zeldaret/oot checkout, pinned at
`62a67e2fecc66386f054973d9557dc327da90e30`, with the user's **NTSC 1.1**
reference build and generated assets already prepared. Do not download ROMs,
rebuild the existing ARM32 target, or change the original checkout.

```sh
python3 tools/oot-arm64-compile.py /path/to/prepared/zeldaret-oot \
  --out /path/to/new/private/oot-arm64-bringup \
  --cc /path/to/aarch64-linux-gcc \
  --nm /path/to/aarch64-linux-nm --jobs 6
```

Use the previously verified BananaOS-compatible Bootlin toolchain, or a
native AArch64 compiler for compile-only checks. The workspace must be new
and outside both checkouts. The existing `oot-build.sh` remains unchanged.
On failure, aggregate compile-report.json by category; preserve logs
locally. The compile gate deliberately returns nonzero if any selected
unit fails. Do not start a second full build until the errors are grouped.

## Explicit blockers and integration design

1. **Static display lists.** Original gsDma1p/gsDma2p/gsSetImage macros
   store addresses as unsigned int in static initializers. LP64 compilers
   may reject these pointer relocations. Preserve the 8-byte Gfx wire ABI;
   implement generated fixups or an explicit static asset translation,
   not a global 64-bit expansion of Gfx or blind pointer truncation.
2. **ROM asset layout.** The current swap map compares 32-bit object
   layouts and swaps bytes; it cannot expand pointer-bearing records.
   Soundfont conversion in port/audio/audio_font.c uses explicit 32-bit
   offsets (Sample 0x10, Instrument 0x20, Drum 0x10). Native pointer-bearing
   structures need separate bounded wire-to-host conversion, including
   relocation of shared samples. Audio must not interpret 32-bit ROM bytes
   as native pointers. The remaining asset/scene/actor relocation inventory
   must be reviewed before linking/running a game.
3. **Native runtime link.** After compile blockers and asset layout gates,
   add an AArch64 link target with checked guest-address range and native
   relocations, regenerated overlay/asset metadata, separate config/save
   directory, and verified ELF dependencies. The existing fixed text base
   0x80400000 is not proof that all host pointers fit in a guest word.
4. **Actual RGDS64 graphics tasks.** The stable port's
   port/gfx/gfx_hook.c:hook_gfx_task calls gx_render on the scheduler's
   graphics worker (platform/os_hw.c). VI notifications occur inside the
   game lock, and the current video_miyoo.c has its own display worker.
   Replace the duplicate donor graphics objects with a compatible pinned
   adapter, audit differences between this runtime's gfx_priv.h and RGDS64's
   donor revision, then put GLES and swap on one owner thread. VI callback
   only queues the address/blank state; use the VI-selected color target,
   not the provisional last target from capture replay. Maintain ordered
   task completion, yields, framebuffer ownership and CPU read/write
   synchronization; never reset live guest RAM as if it were a replay.
5. **First boot.** Use a separate experimental binary with its own local
   game data and saves, initially 320x240, original 20 Hz simulation,
   no interpolation. Reuse GBM presentation, existing controls and native
   audio after their ABI is validated. Confirm title screen, movement,
   pauses, transitions, audio, save/load, clean exit and launcher recovery.
   Then measure real gameplay and optimize toward 30/60 FPS.

## Scope

This branch is **not yet playable**. The first batch fixes known ABI
defects and makes actual local compilation measurable; it does not
silently bypass missing asset conversions, generate a fake executable, or
claim that RGDS64 is linked into the game. Do not merge until boot and
regression gates pass.

## Follow-up: current mixed runtime, native compile/link gates

The mixed ARMHF/AArch64 branch reached actual outdoor gameplay in RGDS64
issue #3. This native branch now merges the current mixed graphics/audio
runtime, including protocol v3 depth batches and diagnostics. The game
executables are still different architectures; preserve the mixed install
and its known-good inputs.

New native implementation:
- Known pointer-bearing GBI static macros produce explicit markers in
  preprocessed source. Simple file-scope `Gfx[]` initializers lower to
  8-byte commands plus separate full-width native relocation records.
  A post-link ELF64 verifier resolves each word only after checking the
  target section, placeholder, address width and bounded static LOADs.
  Runtime address-bearing macros trap on an unrepresentable pointer.
  Unsupported local/designated/nested initializer shapes fail the unit
  and are grouped in compile-report.json. No global Gfx widening.
- Compile the actual current game and device platform with
  `--profile banana-zc`, pinned RGDS64 source and AArch64 DRM/ALSA
  dependencies. All units keep compiler logs and SHA256 object inventory.
  The first real local compile is still required.
- `oot-arm64-link.py` accepts only a complete successful compile from
  the current revision. It regenerates overlay section ranges, native
  linker symbols and data, then attempts a static AArch64 link and the
  Gfx word fixups. It never runs or stages the result. A native
  boot guard and mode 0600 keep link probes non-runnable.
- Separate native soundfont decoder constructs bounded LP64 graphs from
  big-endian offsets, with shared sample/book/loop identity and explicit
  sample-bank address resolution. Public-header ABI assertions compare
  the native Sample/Instrument/Drum/TunedSample offsets, and a synthetic
  fixture verifies aliasing, endian handling and malformed input.
  Not connected to AudioLoad yet: allocation/eviction/preload/DMA
  lifetimes and envelope command validation remain mandatory.
- Asset compile scope and layout audit compare actual local MIPS
  reference objects with AArch64 objects, reporting changed symbol sizes
  and relocation offsets. Same-size is not proof of compatibility; the
  old ARM32 byte-swap recipe is never a native boot certification.

Local private first pass, with the actual BananaOS-compatible AArch64
compiler and AArch64 dependencies (not the ARMHF archive prefix):

```sh
python3 tools/oot-arm64-compile.py "$OOT" --out "$OUT/compile" \
  --profile banana-zc --renderer-source "$RGDS64_SOURCE" --deps "$AARCH64_DEPS" \
  --cc "$AARCH64_CC" --nm "$AARCH64_NM" --jobs 6
# Only after compile-report has zero failures:
python3 tools/oot-arm64-link.py "$OOT" "$OUT/compile" --out "$OUT/link" \
  --cc "$AARCH64_CC" --objcopy "$AARCH64_OBJCOPY"
# Separate extracted asset ABI inventory, no game packaging:
python3 tools/oot-arm64-compile.py "$OOT" --out "$OUT/assets" \
  --scope assets --cc "$AARCH64_CC" --nm "$AARCH64_NM" --jobs 6
python3 tools/oot-arm64-layout-audit.py "$OOT" "$OUT/assets" --out "$OUT/layout"
```

The output locations must be separate, new private directories outside
the source/dependency trees. Report failure groups and aggregate counts
without uploading any ROM, objects, link maps, generated data or carts.
Do not remove the native boot guard merely because the link succeeds.
Typed scene/actor/collision/animation conversion, sample cache/DMA
lifetime and a native asset recipe remain blockers to a real boot.
After those gates, use a separate native session, 320x240, 20 Hz, original
VI ownership and the same worker/SDL; only then measure performance.
