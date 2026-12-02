# OoT Foundation FI + Dobra

Game branch experimental/rgds64-dobra-fi; renderer experimental/oot-dobra-fi, pinned 8eed5235708ad9a896629ae24e6de92d8b836aae; Dobra af65b43132775855fc19c828029c46892c656e38. The renderer composes via the separate Dobra core on the existing graphics owner. It keeps the same SDL BananaOS stacked panel route, two panels and original menu/HUD content. No new map or inventory UI. No RDP coverage experiment, no separate graphics process, no extra GPU readback.

The launcher enables Dobra and FI capability; 20 FPS remains selectable. For a fresh test:
```sh
RGDS_NATIVE_DOBRA=1 RGDS_NATIVE_FI=1 RGDS_NATIVE_FPS=30 RG64_ZC_DECAL_TOLERANCE=resident sh launch-zc.sh
```
Compare at 20/30/60, and at the same FPS with RGDS_NATIVE_DOBRA=0. If the firmware cannot restore the lower panel, the existing overlay fallback is retained. The log [native-dobra] submitted counts accepted composition transactions, not panel flips. [native-fi] and [native-fi-schedule] distinguish canonical tasks, admitted poses and swaps. No stable hardware FPS claim.

The CI produces a ROM-free BananaOS ARM64 renderer package with hashes and Dobra/renderer/donor provenance. The complete local game build still requires the user's original ROM, assets/cart and native audio helper via tools/oot-arm64-build.py. The previous FI executable imports the same versioned DSO ABI; test a copied private package, not the original installation, and never edit or bypass a provenance check to stage an inconsistent official build. For the formal build use the new game and renderer pins together.

### Interactive / FI startup correction

The local ARM64 game was compiled with TARGET_RGDS_NATIVE_AUDIT, and port_main.c subsequently zeroed port_fi_enabled and port_rgds_fps_mode even after the native menu enabled them. The local profile now keeps the explicit native capability; the worker audit still forces canonical. The launcher explicitly requests 60 by default for this experiment; use RGDS_NATIVE_FPS=20 or 30 for A/B, or 0 for the saved preference. The native menu remains selectable in-session. Touch the lower screen to open the menu, then tap its rows or footer. This does not add an inventory/map UI. The new versioned touch symbol requires rebuilding game and renderer together. Logs report export failures and actual intermediate owner draws/swaps; the performance and physical touch remain unverified on RG DS.
