# ARM64 audio PI request ownership

The native generator's `oot-arm64-audio-dma.py` applies to the private
LP64 tree after the ordinary native soundfont/cache patches. It does not
change the donor's mixer, sequence scheduling, cartridge bytes, host
audio backend, or firmware volume.

- **Admission is not completion.** The original `AudioLoad_Dma` ignored
  `sDmaHandler`'s result. A rejected request created no completion, but the
  sync copier, sample frame counter, and slow/async loaders still waited
  or exposed the buffer. The native generated helper checks admission. It
  stops with the stage and reason on unsupported requests or a rejection
  so no invalid audio data is passed off as success. No silent/muted
  fallback or fabricated completion.
- **Bounded descriptor ownership.** A sample cache hit needs no new PI
  descriptor. If either frame completion array is full, new allocation
  uses the existing unavailable-sample result before touching either
  reuse queue. A per-frame request becomes counted only after admission.
- **One accepted, one completion.** The native worker copies from fields
  captured at admission, and returns the original message pointer once.
  The destination buffer and queue must stay live until receipt; the
  producer must not recycle the descriptor before then. Small reads
  still finish copying before returning so the mixer can immediately
  reference the samples. Large reads stay asynchronous. If the mailbox
  can't accept a required completion, fail explicitly on the scheduler
  thread instead of dropping it and hanging a blocking waiter. Ordinary
  retrace events retain their usual non-blocking behavior.
- **Reset boundary.** The audio update owns when to stop new synthesis
  after PreNMI. The native DMA helper still completes a legitimate final
  request from the already-running update/load path. An independent
  reset timer gate inside the DMA helper previously rejected that request
  without providing the expected completion.

The ROM-free source patch test links the real generated loader and PI
worker. Synthetic success checks verify exact small/large read bytes, one
completion each, a cached read under descriptor pressure and last-step
reset completion. Admission rejection and a full completion mailbox
exercise the two explicit failure paths. This proves the local contract
only; booting the retail game and checking continuous audio/graphics on
the RG DS is separate.
