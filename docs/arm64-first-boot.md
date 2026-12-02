# Private ARM64 first-boot path

The mixed ARMHF executable / ARM64 worker is still the hardware test baseline.
The ARM64-only branch has separate local asset, audio and link gates.
No ROM, extracted assets, converted carts or game executable may be uploaded to CI.

From a clean checkout of this branch, with the pinned locally prepared
ntsc-1.1 decomp, compatible AArch64 compiler and dependencies:

```sh
python3 tools/oot-arm64-compile.py "$OOT" --scope assets --out "$PRIVATE/native-assets-objects"
python3 tools/oot-arm64-assets.py "$OOT" "$PRIVATE/native-assets-objects" \
  --base-cart "$PRIVATE/oot.cart" --out "$PRIVATE/native-cart"
```

Inspect asset-report.json and native segment link logs. Exit 2 means unresolved
coverage, not a valid boot candidate. Review changed layouts against actual
DMA and segmented-offset consumers; provide --review only with concrete
per-segment reasons (retain/relayout maps), never a blanket approval.
Use a new output directory after fixing problems.

```sh
python3 tools/oot-arm64-compile.py "$OOT" --profile banana-zc \
  --renderer-source "$RGDS64" --deps "$AARCH64_DEPS" --out "$PRIVATE/native-game-objects"
python3 tools/oot-arm64-link.py "$OOT" "$PRIVATE/native-game-objects" \
  --native-assets "$PRIVATE/native-cart" --out "$PRIVATE/native-link"
python3 tools/oot-arm64-stage.py "$PRIVATE/native-link" "$PRIVATE/native-cart" \
  "$WORKER" "$PRIVATE/ZeldaOoT-ZC-ARM64-first" --audio "$AUDIO_BRIDGE"
```

Use the complete reviewed cart directory, not the initial incomplete probe.
The linker embeds the native cart identity; stage checks source checksums,
architecture and renderer revision. The isolated launcher uses a fresh
save directory and disables optional static sharing and interpolation for
the initial boot. The runtime verifies the cart before device initialization.
Use the official Ports launcher and retain zc-session.log locally.

Native soundfonts now decode into the original audio-cache allocation, with
original wire-size DMA and expanded native pool capacities. Optional sample
preloads are disabled for bring-up; on-demand sample DMA remains enabled.
This is not an audio quality or hardware verification. After first boot,
validate actual audio, scene transitions, actor/skeleton data, partial ROM
DMA, memory bounds and pacing. Passing synthetic CI is not proof of game boot.

## One-command local build (SM64 recipe approach)

Reuse the existing SM64 release-derived BananaOS 0.5.3.6 SDK. Do not
rebuild the SDK or renderer if the matching worker package is available.
Use an AArch64 static DRM/ALSA prefix built against the same SDK, not the
ARMHF prefix. The verified private USA Rev 1.1 z64 ROM is an input only;
the builder never distributes it.

```sh
python3 tools/oot-arm64-build.py "$OOT" \
  --sdk "$BANANA_SDK" --deps "$AARCH64_DEPS" \
  --renderer-source "$RGDS64_WORKER" --platform-source "$RGDS64_NATIVE_PLATFORM" \
  --rom "$ROM_US_REV1" \
  --base-cart "$BASE_CART" --worker "$WORKER" --audio "$AUDIO_BRIDGE" \
  --out "$PRIVATE/native-first" --check-only
# Repeat without --check-only to execute the actual pipeline.
```

The script uses the SDK's exact compiler, linker, nm and objcopy (preserving
Bootlin wrapper names), verifies every member of both static archives and
links a real DRM/ALSA dependency probe. It checks ROM identity and base cart
DMA layout, source pins and worker hashes before any full asset/game build.
If asset coverage needs review, inspect native-cart/asset-report.json and its
layout_deltas. Restart into a new output directory with --asset-objects
pointing to the previous complete asset compile and --review to supply the
specific verified segment review. --game-objects can reuse a matching
complete runtime inventory. No blanket approval and no launch from CI.

The ROM-free native-platform CI job compiles the actual full host platform,
including the current RG DS device input/audio/display code, against the
patched pinned decomp headers. It uses native AArch64 GCC and distro
development headers; this is compile-only, not a substitute for the
BananaOS SDK static link or the real extracted game/asset inventory.

### Reusing unaffected objects after a source change

Pass `--reuse-asset-inputs /path/to/old/asset-objects` and/or
`--reuse-game-inputs /path/to/old/game-objects` to a new private build. These
are per-unit caches, not whole-report substitutes. The current compiler
still generates and checks each translation unit's preprocessed, lowered
inputs. It only copies AArch64 relocatable objects when their code generation
inputs and saved object hashes match. Platform sources and inline assembly
still compile normally. A report predating per-unit fingerprints just
produces a cache miss. Keep prior results local; do not share the objects or
reports extracted from a private ROM.

The new compile report names the current commit and labels copied objects
with both the prior report and the original compile revision. Link and
pack still check the full set of current objects and all their usual safety
gates. The build does not edit prior reports or objects.

## Shared RGDS64 platform

The optional `--platform-source` selects the pinned [common RGDS64
platform][platform] (`000e500`; use a separate clean source checkout).
The verified zero-copy worker/protocol still uses its existing renderer
pin. The build receipt, compile report and staged provenance record the
two commits independently. Omitting the argument retains the original
input implementation for existing build scripts.

This is an input integration, not an SDL or renderer migration. The native
evdev input path feeds F and START into the same portable menu recognizer
as SM64. On a recognized chord it toggles the existing OoT menu through the
worker. F alone never exits; autorepeat does not retoggle; both buttons
must be released before rearming. The old hybrid and software input routes,
wire menu rows, per-game timing and native audio/helper are unchanged.
CI runs the adapter test on AArch64 and compiles the actual device source
using this shared path. On hardware check the physical mapping, both
chord orders, standalone START and input return from the worker overlay.

[platform]: https://github.com/Luiz-Wendland/rgds64/tree/000e5008b12599a16f1f6acb495d87e4c48531e7/ports/common

## Direct native profile — banana-local (runtime consolidation)

Branch experimental/arm64-runtime, based on the validated local profile.
The renderer pin is 88e438797ef7383081d522b86bcddc13e2feeaf0 (RGDS64 experimental/native-runtime).
The private build and native cart gates are preserved. This profile
compiles port/rgds/native_runtime.c instead of zero_copy.c; the v4 client,
local compatibility client and FI wire exporter are not linked. The
decomp's internal Port_Zc hook names remain for source compatibility.

Guest RAM is a private anonymous fixed mapping, never a memfd.
The native library validates actual mapped public-request ranges; its
trusted nested Fast3D pointers are not a sandbox. Graphics is one owner
thread in the same game process, with shared SDL/GLES lifecycle, panel
geometry and wakeups. Statistics are sampled every 120 tasks rather than
requesting a statistics reply on every graphics task.

The common SM64 RgdsMenu handles real evdev snapshots, release latches,
menu rows, help, exit confirmation and native-menu.cfg (RGDSM1).
The native DSO renders that view via RGDS64_LOCAL_2. The only target
is canonical 20 FPS. F alone never exits. F+START toggles the menu;
the D-pad/A/B navigate. The menu blocks input but does not freeze simulation.
Host swap measurements use the shared SM64 presentation clock. Optional
RGDS_NATIVE_PACE=1 limits burst swaps with interval 0; off by default
until measured on hardware. Native audio output remains the proven audio
helper. In-process refers to graphics, not a claim that all audio code
has been consolidated.

### Build only the native library (reuse the SM64 SDK)

```sh
python3 tools/oot-arm64-local-package.py \
  --renderer-source "$RGDS64_LOCAL" --donor "$OOT_MIYOO_PINNED" \
  --sdk "$BANANA_SDK" --out "$PRIVATE/rgds64-local-dso"
```

This delegates to RGDS64's manifest-driven tools/native-library-package.py.
No new SDK build or full renderer/worker/SM64 build is required. Or use
the matching BananaOS CI package (not the Ubuntu smoke artifact).

### Build and stage the actual private game

```sh
python3 tools/oot-arm64-build.py "$OOT" \
  --profile banana-local --sdk "$BANANA_SDK" --deps "$AARCH64_DEPS" \
  --renderer-source "$RGDS64_LOCAL" --local-package "$PRIVATE/rgds64-local-dso/package" \
  --rom "$ROM_US_REV1" --base-cart "$BASE_CART" --audio "$AUDIO_BRIDGE" \
  --out "$PRIVATE/oot-arm64-runtime" --check-only
# Repeat without --check-only to compile, link and stage.
```

The same shared SDK parser used by SM64 validates compiler/sysroot
paths. The local ELF is a non-PIE dynamic AArch64 executable with one
shared firmware libc. The linker checks fixed Gfx fixups and guest ELF
range budgets and audits the firmware loader. No --worker argument.
The destination ZeldaOoT-ZC-ARM64-local is separate from previous
installs, and includes the shared companion-panel handoff. Launch
through BananaOS Ports; not through competing DRM owners over SSH.
Settings and saves are per-installation. Launcher uses RGDS_NATIVE_*
graphics options, not old worker variables.

### Validation gates

ROM-free CI compiles all actual platform units and checks that the
legacy transport objects are absent. It links a fixed-address synthetic
ELF with the real game hooks and native DSO, validates the symbol versions,
checks that the ELF does not import the old client/memfd/socket APIs,
renders canonical display lists, checks color/depth and menu actions,
and runs an isolated staged launcher. Existing worker builds stay
separate recovery candidates. Only a private ROM/assets build and real
BananaOS first boot can establish gameplay and physical display/audio
correctness. No ROM or generated game assets are published.

## Explicit diagnostic-only boot

Normal links and packages still reject incomplete asset review. For a private
banana-local run, pass `--diagnostic` to the build/link/stage tools. It allows
only fully packed segments awaiting semantic layout review; structural failures
(missing symbols, partial coverage, unaccounted objects) remain fatal. An
unreviewed whole retained wire file requires a named `--defer-wire NAME`
on the build/link command. This is deferral, not approval. The diagnostic
package keeps the original private asset report and uses a new
`ZeldaOoT-ZC-ARM64-diagnostic-*` directory with isolated saves. CRC, exact
cart identity, provenance, loader, memory and Gfx fixup gates still apply.
The existing runtime --native-first-boot guard remains mandatory.

The normal pipeline now compiles/validates the runtime layout before
asset packing and passes --runtime-probe. For incomplete packs the packer
still exits 2; only an explicit diagnostic pipeline may proceed.
Do not upload the private plan, generated ELF, cart, or asset data.

### Resume a verified ID-zero private link without rebuilding the game

If the older private cart already exists and its `relink-plan.json` passes
`--check-only`, keep that exact original checkout, outputs and environment.
Fetch the diagnostic tools into a separate worktree. Do not update the
checkout referenced in the original plan. Run from the recorded cwd:

```sh
python3 "$DIAG_TOOLS/tools/oot-arm64-diagnostic.py" "$OLD_LINK/relink-plan.json" \
  --out "$NEW_LINK"
python3 "$DIAG_TOOLS/tools/oot-arm64-link.py" --check-only "$NEW_LINK/relink-plan.json"
python3 "$DIAG_TOOLS/tools/oot-arm64-stage.py" "$NEW_LINK" "$EXISTING_CART_DIR" \
  "$PRIVATE/ZeldaOoT-ZC-ARM64-diagnostic-retry" --diagnostic \
  --audio "$AUDIO_BRIDGE" --local-package "$LOCAL_PACKAGE" --platform-source "$RGDS64"
python3 "$DIAG_TOOLS/tools/oot-arm64-stage.py" \
  --verify-package "$PRIVATE/ZeldaOoT-ZC-ARM64-diagnostic-retry"
```

The resume tool verifies the old plan, cart and matrix address and changes
only the generated native_identity object in the recorded final link. It
reruns Gfx fixups, guest layout checks and the actual firmware loader audit.
It does not rewrite the old plan/report, rebuild game objects, repack assets,
or turn outstanding coverage into certification. If a non-layout issue
blocks it, it prints exact entries, not a generic pending count.

### Existing plan with the recorded RGDS64 SDK bytecode cache

The normal build/clean-source gates are unchanged. A previously verified
banana-local plan at the pinned renderer revision may have recorded only
`tools/__pycache__/rgds_sdk.cpython-314.pyc` as untracked, with an empty tracked
patch. Do not delete that file or rewrite the original source receipt.
For this specific case use `--accept-renderer-sdk-cache` on the resume
command. The recorded hash, live source-state check, pinned SDK helper
source and renderer DSO identity still must match. The cache is never used
as a resume linker input. The exception is recorded in the new link report
and plan, not applied to normal builds.

For the two unreviewed raw baserom segments identified in the existing cart,
use `--defer-wire bump_texture_static --defer-wire softsprite_matrix_static`
only if these are exactly the two entries reported as missing native source.
The deferrals leave the original report and all outstanding reviews intact.
`--preflight-only` checks the complete resume admission path before any
compilation or relink.
