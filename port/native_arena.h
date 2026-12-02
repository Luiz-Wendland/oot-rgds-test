#ifndef OOT_NATIVE_ARENA_H
#define OOT_NATIVE_ARENA_H
#include <stddef.h>
#include <stdint.h>

int port_native_arena_span(uintptr_t lo, uintptr_t hi, uintptr_t dest, size_t size);
int port_native_arena_tail(uintptr_t head, uintptr_t tail, size_t size);
void port_native_arena_sample(const char* area, size_t capacity, size_t free_bytes, size_t request);
void port_native_arena_reject(const char* area, size_t request) __attribute__((noreturn));
#endif
