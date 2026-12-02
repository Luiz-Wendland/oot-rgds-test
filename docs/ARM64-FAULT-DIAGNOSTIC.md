# Native ARM64 fault record

For Linux/AArch64, process-fatal `SIGSEGV`, `SIGBUS`, `SIGFPE`,
`SIGILL`, and `SIGABRT` now emit one short best-effort stderr record and
exit with the existing launcher status 139. The private native Ports
launcher captures stderr in `zc-session.log`.

```text
[oot-arm64-fault] sig=11 code=2 addr=0x0000ffff00001000 pc=0x0000000008401234 lr=0x0000000008401000 sp=0x0000ffff00002000
```

- `sig` is the Linux signal number; `code` is its signed `si_code`.
- `addr` is the kernel-reported access or instruction address when the
  signal carries one. A user-sent signal, abort or generic kernel code
  uses `-` instead of treating non-address fields as an address.
- `pc`, `lr` (x30) and `sp` describe the interrupted AArch64 thread, not
  the handler's own stack. LR is a register, not a guaranteed backtrace.
  `-` means the context was unavailable.

Keep the exact build/commit and artifact identification. For a **non-PIE**
main-executable PC, use the matching unstripped private ELF:

```sh
aarch64-linux-gnu-addr2line -f -C -e /private/build/oot-zc 0x0000000008401234
```

A PIE or shared-library address needs the appropriate mapping/load bias
and corresponding private debug ELF. The fault line alone cannot assign a
library PC to a file. Resolve addresses offline; do not upload ROM, saves,
executable or a diagnostic dump by default.

The fault path does not unwind, inspect the raw interrupted stack, acquire
engine locks, run cleanup or invoke an external symbolizer. Its only
external calls during a fault are one `write` and `_exit`. The installed
alternate stack applies to the starting thread; other threads handle their
fault on their own stack. A destroyed worker stack or unusable stderr may
prevent any record. Software-hang diagnostics via `SIGUSR2`, normal exits
and the legacy ARM32 handler are unchanged.

## ROM-free tests

```sh
./tests/arm64-fault.sh
AARCH64_CC=/path/to/aarch64-buildroot-linux-gnu-gcc \
AARCH64_RUNNER=qemu-aarch64 ./tests/arm64-fault.sh
```

The host test forks a child for real aborts and a protected-page write on
a worker, verifies the address record and legacy exit status, checks
closed stderr and verifies the existing SIGUSR2 handler is not replaced.
The static AArch64 fixture additionally checks PC against the exact
faulting instruction and sanity-checks LR/SP when run on ARM64 or QEMU.

### Match crash addresses to their build

The experimental ARM64 runtime logs `build_id=<GNU build ID> cart_id=<id>`
before cart validation. Match the ID to `build_id` and `elf_sha256` in the
private `link-report.json`. Keep the final unstripped ELF, not just the
first-pass or pre-fixup ELF. Use `readelf -n <elf>` to confirm its ID and
then `addr2line` for main-executable PC/LR addresses. An address from a
shared library must instead be resolved against that library and its load
address; do not feed it directly to the main executable's symbolizer.

### Verify and repeat a private link

The final-link command writes a private `relink-plan.json`, even if a
link stage fails. It records the original invocation and working
directory, the ordered game and platform objects plus generated inputs,
both linker argument lists, hashes of tracked toolchain/SDK files,
libraries and linker scripts, port/decomp revisions, cart identity,
and the final ELF and map identities after validation.

From the original working directory and SDK environment:

```sh
python3 tools/oot-arm64-link.py --check-only /private/link/relink-plan.json
```

This verifies revisions and tracked files without invoking the recorded
commands, compiler, or linker. The plan references local files; it is not
a portable package. To relink, repeat the recorded top-level invocation
with a **new** `--out` directory after fixing any mismatch. Do not replay
only the second linker command: the normal tool also regenerates overlay
and symbol inputs, applies Gfx fixups and checks the loader and boot
eligibility. If the source revision changed, generate a current compile
report with `--reuse-objects` and the previous compile directory; do not
edit an old report to pass the gate. Keep plans, maps, logs, ROMs, carts
and ELF artifacts private.

### Build and staging gates

The compile receipt records source revisions and local changes, the
compiler and dependency fingerprints, a separate ordered unit manifest,
and per-unit flags and hashes. For a linkable manual `banana-local`
compile, pass the same `--sdk` used for linking. For a new receipt, use
`--reuse-objects` with the previous output: only matching, verified
objects are copied. An older receipt is not a final-link input.

The linker validates complete object membership, canonical paths,
ELF64/AArch64 relocatable type, and object content before invoking the
linker. Final ELF validation checks the *patched* memory layout. For
BananaOS the firmware loader lists dependencies without running the
game: every resolved DSO must be from the SDK or be the exact pinned
renderer. The final ELF, map and dependencies are recorded by hash.

A boot-eligible candidate must come from clean committed source, with a
reviewed cart from the same source/compiler inputs. Regenerate the cart
report with the current tools rather than reusing or editing a receipt
from another revision. The stager checks the launcher source, ELF build
ID, renderer, cart digest and trailer, verifies its private copy, and
atomically publishes only into a new directory. It never overwrites an
existing Ports install. On a Linux filesystem with atomic no-replace
rename, use this after copying a private package and before launching:

```sh
python3 tools/oot-arm64-stage.py --verify-package /private/ZeldaOoT-ZC-ARM64-local
```

This is an integrity check against the staged receipt, not a signature
or gameplay certification. It leaves the saves alone. The diagnostic
first boot stays at 20 FPS without interpolation.
