# Experimental ARM64 geometry interpolation

Branches: `experimental/rgds64-native-fi` (game) and `experimental/oot-foundation-fi` (renderer). The renderer pin is 52ea092a99063d7984b3c833624611a3431c0cfe. No main/dev changes. The old installed game and library must remain together; this game executable imports two new RGDS64_LOCAL_3 symbols, while the old 15 exports and ABI 1 structs remain unchanged.

Build the game with the usual local BananaOS recipe and a legally supplied local ROM; the CI builds the renderer and ROM-free game-facing fixtures only. Use a new session directory and independent save copy. Launch with:

```sh
RGDS_NATIVE_FI=1 RGDS_NATIVE_FPS=30 RG64_ZC_DECAL_TOLERANCE=resident sh launch-zc.sh
```

F+START: choose 20/30/60 in the FPS row. `RGDS_NATIVE_FPS` is an optional startup override, not a change to simulation timing. Without RGDS_NATIVE_FI=1, retain the original 20 Hz menu. Do not enable the projected RDP raster, memory blend, color quantization or depth-TMEM experiments for this comparison.

20 = canonical only; 30 = donor alternating 1/3+canonical and 2/3-only groups; 60 = two intermediates + canonical per tick. The game logic, audio and VI remain unchanged. Genuine donor pose records (matrices, skin vertices, tile scrolls and 2D commands) are replayed on the graphics owner using separate color/depth/texture pools. No guest remap or worker process. Invalid pose, pause/preview, feedback, and over-budget frames fall back to canonical. Host submission cadence is not physical panel FPS; logs distinguish canonical tasks, intermediate presentations/swaps, dropped frames and budget skips.

This is an unverified physical candidate. Measure a scene-matched 20/30/60 A/B at 320x240 Resident. Confirm input/game speed, audio, camera cuts, pause/preview, HUD and both panels. Do not copy the new DSO alone into the existing game package. Synthetic tests and QEMU cannot certify Mali performance.
