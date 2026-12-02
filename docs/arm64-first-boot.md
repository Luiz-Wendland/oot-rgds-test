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

## Direct native profile — banana-local

This is the separate `experimental/arm64-local` integration branch.
It retains the native asset/audio and cart gates and compiles the real game
against the RGDS64 local compatibility client instead of zc_client.c. The
renderer uses the original game memory, one graphics-owner thread and the
versioned ELF DSO. The game is a non-PIE AArch64 ET_EXEC with the shared
firmware libc, SDL/EGL, DRM and ALSA dependencies; it is not the old static
game executable with a second libc loaded by dlopen. No graphics worker,
socket, static mirror or remapping is used. The RAM allocation fd retained
by the compatible API is local-only and closed at startup.

Use RGDS64 native-portability commit 73df3aada5149ea208a1cddbc6a493737e10eee1 and its matching **BananaOS**
package (not the Ubuntu ARM64 smoke artifact). Use the same SDK and native
DRM/ALSA headers as the SM64 port. The dynamic dependency probe uses the
actual release rootfs with qemu-aarch64 before private compilation. No
game or ROM data is executed by the loader trace.

```sh
python3 tools/oot-arm64-build.py "$OOT" \
  --profile banana-local --sdk "$BANANA_SDK" --deps "$AARCH64_DEPS" \
  --renderer-source "$RGDS64_LOCAL" --local-package "$RGDS64_BANANA_PACKAGE" \
  --rom "$ROM_US_REV1" --base-cart "$BASE_CART" --audio "$AUDIO_BRIDGE" \
  --out "$PRIVATE/oot-arm64-local" --check-only
# Repeat without --check-only to build and stage.
```

No --worker argument in this profile. The local package and checkout must
match the exact pin. The staged directory is ZeldaOoT-ZC-ARM64-local;
install it separately in BananaOS Ports and launch launch-zc.sh. It includes
the shared companion panel handoff used by SM64 and falls back to the top
menu if that handoff fails. F+START uses the shared input chord and draws
through the SM64 common menu renderer. The only selectable target in this
profile is 20 FPS. Menu blocks input but does not yet freeze the simulation;
it must not be described as real pause. The existing native audio helper
remains unchanged; "in-process" describes graphics only. A separate worker
build is still the reference/recovery profile, not a runtime fallback.

The ROM-free CI builds the actual game-side platform and runs its actual
graphics hooks against the DSO using a synthetic display list, checked
native Gfx relocation, VI, color sync, menu and clean shutdown. It also
runs a synthetic staged launcher, with no worker installed. This proves
the tested integration boundary, not the complete private game link,
native asset conversion, physical panel output, real audio or gameplay.
Do not publish any private generated executables, cart, saves or assets.

### Build only the renderer locally, without waiting for the CI package

With the same already-prepared SM64 SDK and the exact pinned local RGDS64
and oot-miyoomini donor checkouts:

```sh
python3 tools/oot-arm64-local-package.py \
  --renderer-source "$RGDS64_LOCAL" --donor "$OOT_MIYOO_PINNED" \
  --sdk "$BANANA_SDK" --out "$PRIVATE/rgds64-local-dso"
# Use "$PRIVATE/rgds64-local-dso/package" as --local-package.
```

This invokes CMake only for rgds64-oot-local-shared (and its dependencies),
not the worker, tests or SM64. It produces the same SONAME, SHA256 and
renderer-commit package contract as CI. The local game preflight still
performs the firmware loader check and rejects incompatible packages.
