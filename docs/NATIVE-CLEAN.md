# Native-clean ARM64

New line from upstream oot-miyoomini 2a7f3799fc56d76db6587f0770b2585de25bf8a5.
LP64 and the direct native platform are selectively carried forward from
f8d5a2f181c2e8105fbff5594507fd54a4d60b46. This is not a new decomp or a
claim of hardware success.

The first baseline uses the existing pinned in-process GLES renderer at
20 Hz. No graphic worker, socket, memory mirror or alternate renderer is
introduced. The old software/ARM32 release and diagnostic branches remain
available for reference. Preserve the original game, translations and
enhancement sources; do not claim feature parity or enable legacy states
without ABI verification.

The clean asset contract validates byte-only Navi hint commands against
the original reference bytes and the converted cart. Sixteen exact opaque
or unsupported segments remain explicitly deferred in diagnostic builds,
not approved. Structural, relocation, matrix, cart CRC, source provenance,
loader and renderer gates remain unchanged. No blanket layout approval.
Unexpected inventory stops the build. The normal release gate stays strict.

Build via the private pinned recipe in RGDS64. Local incremental builds can
pass --reuse-asset-inputs and --reuse-game-inputs to the existing driver.
--reuse-cart accepts a prior private native-cart directory only when all
validated asset bytes, the base cart, reference, linker, packer, wire
contract and gIdentityMtx match. Otherwise it repacks; corrupt matching
caches are rejected. All outputs remain private.

Acceptance: full AArch64 link, validated private package, title, first
playable scene, JPEG backgrounds, transitions, sound and clean exit. Only
then compare rendering and restore interpolation, menu options and saves.
The first CI run must not be described as gameplay.
