# Private ARM64 first-boot path

The mixed ARMHF executable / ARM64 worker is still the hardware test baseline.
The ARM64-only branch has separate local asset, audio and link gates.
No ROM, extracted assets, converted carts or game executable may be uploaded to CI.

From a clean checkout of this branch, with the pinned locally prepared
ntsc-1.1 decomp, compatible AArch64 compiler and dependencies:

```sh
python3 tools/oot-arm64-compile.py "$OOT" --scope assets --out "$PRIVATE/native-assets-objects"
python3 tools/oot-arm64-compile.py "$OOT" --profile banana-zc \
  --renderer-source "$RGDS64" --deps "$AARCH64_DEPS" --out "$PRIVATE/native-game-objects"
python3 tools/oot-arm64-link.py "$OOT" "$PRIVATE/native-game-objects" \
  --out "$PRIVATE/runtime-probe"
python3 tools/oot-arm64-assets.py "$OOT" "$PRIVATE/native-assets-objects" \
  --base-cart "$PRIVATE/oot.cart" --runtime-probe "$PRIVATE/runtime-probe" \
  --out "$PRIVATE/native-cart"
```

Inspect asset-report.json and native segment link logs. Exit 2 means unresolved
coverage, not a valid boot candidate. Review changed layouts against actual
DMA and segmented-offset consumers; provide --review only with concrete
per-segment reasons (retain/relayout maps), never a blanket approval.
Use a new output directory after fixing problems.

```sh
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
  --renderer-source "$RGDS64" --rom "$ROM_US_REV1" \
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

## Private bring-up result at `53b501d`

With BananaOS 0.5.3.6 and RGDS64 worker `4a051de`, the complete compile
produced 1,179 asset objects and 727 runtime objects. The static link
and guest-memory check passed. The room display-list reference to
`gIdentityMtx` resolved from the native ELF and was unchanged in the
link probe using the packed cart.

The packer produced 1,016 native segments and retained 475 original
segments. It exited with incomplete coverage: 729 segments need review
of changed layout and 18 segments without native source need explicit
wire-format review. The output is a private link probe, not a staging
candidate. No device boot, input, audio or gameplay was verified.

### Cart checks reusing the compiled objects

- The two Navi hint segments match the reference bytes and are consumed as
  fixed four-byte commands. Link animation records retain their sizes;
  573 frame arrays use native little-endian halfwords. Player animation
  headers relocate their frame references before partial DMA.
- All 4,250 English, Japanese and staff message payloads match the
  reference bytes. The linked message tables point to the corresponding
  native payload starts in order. The repack with these six reviews has
  1,016 packed, 477 retained and 741 unresolved segments.
- The packed DMA table agrees with all 706 linked scene room-list entries
  checked. The 13 entries labeled Kokiri in the handoff actually belong to
  Hyrule Field (`spot00_scene` and `spot00_room_0`). Kokiri Forest is
  `spot04_scene` and rooms 0–2; those packed layouts are still unresolved. The packed
  `spot00_scene`, `spot00_room_0`, `gameplay_keep`, `object_link_child`,
  `title_static`, `z_select_static`, and `object_opening_demo1` payloads
  match their pack-report checksums at their DMA physical offsets.
  This verifies routing and bytes, not the layout of every structure
  inside those payloads.

### Remote audit handoff

The [handoff Gist](https://gist.github.com/Luiz-Wendland/0da57907836ceb6bba1b31a7fecc8eb0)
contains the per-segment packing report and layout deltas, referencing
source files, the accumulated review, room DMA checks, and link and
layout summaries. For large JSON files, use `gh gist clone
0da57907836ceb6bba1b31a7fecc8eb0` to retrieve the complete files.
These are audit metadata. Repacking and device validation still require
the private local inputs and compiled objects from `53b501d`.

See [the first-boot consumer audit](arm64-consumer-audit.md) for open
layout checks and the separate in-process runtime status.
