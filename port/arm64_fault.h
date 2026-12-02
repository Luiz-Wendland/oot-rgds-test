#ifndef OOT_ARM64_FAULT_H
#define OOT_ARM64_FAULT_H

#if defined(__linux__) && defined(__aarch64__)
#define OOT_HAS_ARM64_FAULT_HANDLER 1
#else
#define OOT_HAS_ARM64_FAULT_HANDLER 0
#endif

#if OOT_HAS_ARM64_FAULT_HANDLER || defined(OOT_ARM64_FAULT_HOST_TEST)
/* Install once on the main thread, before worker startup. A failure is
 * reported through errno; valid signal/stack installations are left in place. */
int oot_arm64_fault_install(void);
#endif

#endif
