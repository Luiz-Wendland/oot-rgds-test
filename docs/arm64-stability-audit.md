# ARM64 stability audit: OoT and SM64 on RG DS Plus

Baseline: public OoT `bb952af`, pinned decomp `62a67e2`, and the recorded
[BananaOS first-boot report](https://github.com/Luiz-Wendland/oot-rgds-test/issues/1).
The diagnostic cart passed its launch check; direct GLES initialized and
recorded one present and one swap before the audio-thread abort. That does
not validate the title screen, gameplay, assets or stable frame pacing.
The private executable and cart were not inspected during this pass.

## Parity contract

Both ports should use BananaOS-native display/input/POSIX facilities, a
separate experimental entry and save directory, and one owner for each
graphics context and controller. That is an invariant to test, not a claim
that the two implementations already share every component. SM64's
30 Hz simulation and OoT's 20 Hz simulation must stay title-specific, as
must the mixers and save formats. The render backend is not changing in
this bring-up. Test OoT at canonical 20 FPS without interpolation; keep
ARMHF and its working audio route as the comparison baseline.

## Batch 1: native message outputs

The pinned donor sends scalar command words through libultra queues whose
native receive type is pointer-sized. The output object passed to
`osRecvMesg` must therefore be `OSMesg`, even if the payload is later
decoded as a 32-bit word. Use NULL when the payload is discarded. Never
narrow the queue type globally: other queues carry actual native pointers.

| Source | Consumer | Outputs brought into the native contract |
| --- | --- | --- |
| audio/internal/thread.c | AudioThread_UpdateImpl | command payload |
| audio/internal/thread.c | func_800E5E20 | load result word |
| audio/internal/thread.c | func_800E5EDC | specification reply |
| audio/internal/load.c | AudioLoad_ProcessSamplePreloads | consume payload, discard reset result |
| audio/internal/load.c | AudioLoad_ProcessScriptLoads | script slot payload |

Both affected generated translation units compiled for Cortex-A55 with
the stack protector enabled. This is a confirmed incompatibility in the
donor source, not proof that the private build's abort is resolved. Audit
casts in post-patch sources in scope. Typed pointer outputs are not the
same issue; N64DD, libleo and donor libultra I/O are not compiled for this
profile. Do not suppress stack checks or silence audio.

## Subsequent batches and acceptance criteria

2. **Audio and DMA.** Trace submission and completion separately: a failed
   enqueue must not create an unconditional wait. Confirm return values
   along the full call chain. Check HLE RAM access widths and Acmd
   address representability without widening the wire format. Exercise
   soundfont bounds, discard/reload, sync/async lifetime and heap usage.
3. **Arenas.** Measure capacity, live/peak use, largest free block and
   refusals in the game arena, object bank, audio heap and overlapping room
   transition. The object bank is inside the gameplay budget, not additive.
   Check destination capacity before DMA, even when asserts are off.
4. **Assets by consumer.** Preserve pending counts from each specific
   report; don't conflate them across runs. Audit computed animation frames,
   font/HUD/inventory/title/file-select strides, segmented pointers, scene
   and collision layouts, and two adjacent rooms. In-bounds VROM alone does
   not mean correct contents. Keep the room DMA checks already done.
5. **Crash diagnostics and build reuse.** Capture ARM64 register context
   using signal-safe reporting. Incremental object reuse must be based on
   effective source/dependency hashes, compiler, flags and ABI; never erase
   a provenance mismatch to reuse a file.

Hardware acceptance: same private cart only if its provenance still
matches, relink with proven-compatible objects, install under a separate
experimental entry, keep original saves and ARMHF intact. Verify
audio start, title, file-select, new isolated save, Kokiri Forest,
gameplay, inventory and room transitions in that order. Preserve private
data on the user's machine. No performance or stability claims from
compile-only or host tests.

## QoL queue (after stability, low risk first)

1. Confirm classic SM64 camera and per-title bindings; keep a single input owner.
2. Use a consistent pause shortcut and suppress inputs until release on resume.
3. Persist resolution and other preferences per title with last-good fallback.
4. Offer an opt-in HUD that distinguishes simulation, swaps and panel flips.
5. Expose per-title presentation rates only after comparable hardware tests;
   never change the simulation rate to make the FPS indicator look higher.

### Arena checks in the diagnostic build

`OOT_ARM64_ARENA_TRACE=1` enables sampled gameplay capacity, use and
contiguous free bytes after reallocating the arena, allocating the object
bank and allocating the room buffer. A rejected allocation or DMA
destination is logged regardless of this setting. Room requests check
their calculated destination against the buffer and the live room before
mutating the current room state. Persistent object loads check their ID,
slot and destination before requesting DMA. No size was increased.

These are point measurements, not a global high-water mark; audio and
actor heaps, transient object loads and real room-transition traces still
need validation. The guard arithmetic passed the AArch64 fixture under
QEMU. The real generated `game.c`, `z_scene.c` and `z_room.c` compiled
through the normal ARM64 static-fixup path.

### Link animation: partial DMA, not whole-file DMA

The prior private report for `53b501d` shows that the packed
`link_animetion` has a moved VROM range and 962 moved exported offsets.
Its existing review already covers sizes and relocations for 967
exports; do not repeat that review. `AnimTaskQueue_AddLoadPlayerFrame`
uses the relocated segment offset and the original
`sizeof(Vec3s) * limbCount + 2` stride. The native patch now bounds
the calculated frame slice against the relocated VROM range before
submitting it and checks the request result. This is a range check,
not new proof of frame content or of all title/inventory textures.
The real generated consumer compiled for AArch64 and a synthetic
last-valid-frame fixture ran under QEMU without private inputs.

### Audio command compatibility

Eight address-bearing Acmd macros and the sample address in synthesis
now verify representability before reducing to a 32-bit word. Acmd
stays two 32-bit words; count, gain and other scalar operands are
unchanged. The direct native HLE checks mapped access across the full
guest span for external RAM copies and persistent states. Its in-DMEM
ADPCM peak scan now follows the same wrap as the decoder. These checks
do not validate every buffer lifetime, audio profile, or force native
PCM onto ARMHF. The next hardware boot must confirm sustained audio
and record the first diagnostics if a span is refused.

### Cross-port launcher review

The SM64 experimental entry redirects directly to `run.log`; the native
OoT entry rotates `zc-session.log` and uses shell noclobber. Noclobber
helps with simultaneous creation, but rotation is not a lifetime lock:
another launch can rotate the file that the current process is writing.
Neither launcher currently takes a lock for the complete session before
opening the shared display/audio devices and that entry's save path.
This is a race permitted by the code, not a measured crash. Test and
standardize a single-instance guard before changing the launcher on
either port. Do not infer a renderer regression from an audio device
busy error if another process is still running.

At this audit tip the ROM-free BananaOS native platform compiled 48/48
units. Seven selected generated game sources compiled with the real
AArch64 toolchain. Scene ABI, arena/frame offsets and the normal/failure
PI fixtures ran under QEMU. None of these tests boots the private game.

The experimental `banana-local` Zelda runtime now claims
`rgds64.native-play.v1` before it creates its save directory or opens the
display/audio devices. This Linux file lock uses volatile storage, not
the SD card, and is released by the kernel when the process dies. The
second cooperating process exits before device initialization. This
does not yet serialize launcher log rotation or protect older ports
that do not make the same claim.
