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
