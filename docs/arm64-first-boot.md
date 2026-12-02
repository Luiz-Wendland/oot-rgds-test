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
