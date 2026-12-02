#include "native_arena.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int port_native_arena_span(uintptr_t lo, uintptr_t hi, uintptr_t dest, size_t size) {
    return lo && lo <= dest && dest <= hi && size <= hi - dest;
}

int port_native_arena_tail(uintptr_t head, uintptr_t tail, size_t size) {
    uintptr_t aligned = tail & ~(uintptr_t)15;
    return head && aligned >= head && size <= aligned - head &&
           ((aligned - size) & ~(uintptr_t)15) >= head;
}

/* Explicit opt-in, taken only at budget and scene boundaries, not per frame. */
void port_native_arena_sample(const char* area, size_t capacity, size_t free_bytes, size_t request) {
    const char* enabled = getenv("OOT_ARM64_ARENA_TRACE");
    if (enabled && !strcmp(enabled, "1") && free_bytes <= capacity)
        fprintf(stderr, "[arm64-arena] %s capacity=%zu used=%zu contiguous_free=%zu request=%zu\n",
                area, capacity, capacity - free_bytes, free_bytes, request);
}

void port_native_arena_reject(const char* area, size_t request) {
    fprintf(stderr, "[arm64-arena] %s refused: request=%zu\n", area, request);
    abort();
}
