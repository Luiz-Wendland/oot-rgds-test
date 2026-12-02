# OoT Foundation FI + Dobra

Game branch experimental/rgds64-dobra-fi; renderer experimental/oot-dobra-fi, pinned 01ffc3c6176ec604aeedc57f6a6e2e31a9a3f2fd; Dobra 28776b7d31f5b4256528957c6bbab3856e2014ce. The renderer composes via the separate Dobra core on the existing graphics owner. It keeps the same SDL BananaOS stacked panel route, two panels and original menu/HUD content. No new map or inventory UI. No RDP coverage experiment, no separate graphics process, no extra GPU readback.

The launcher enables Dobra and FI capability; 20 FPS remains selectable. For a fresh test:
```sh
RGDS_NATIVE_DOBRA=1 RGDS_NATIVE_FI=1 RGDS_NATIVE_FPS=30 RG64_ZC_DECAL_TOLERANCE=resident sh launch-zc.sh
```
Compare at 20/30/60, and at the same FPS with RGDS_NATIVE_DOBRA=0. If the firmware cannot restore the lower panel, the existing overlay fallback is retained. The log [native-dobra] submitted counts accepted composition transactions, not panel flips. [native-fi] and [native-fi-schedule] distinguish canonical tasks, admitted poses and swaps. No stable hardware FPS claim.

The CI produces a ROM-free BananaOS ARM64 renderer package with hashes and Dobra/renderer/donor provenance. The complete local game build still requires the user's original ROM, assets/cart and native audio helper via tools/oot-arm64-build.py. The previous FI executable imports the same versioned DSO ABI; test a copied private package, not the original installation, and never edit or bypass a provenance check to stage an inconsistent official build. For the formal build use the new game and renderer pins together.
