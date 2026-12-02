#include "native_arena.h"
#include <assert.h>
#include <stdint.h>

int main(void) {
    assert(port_native_arena_tail(0x1000, 0x1100, 0x100));
    assert(port_native_arena_tail(0x1000, 0x1100, 0xff));
    assert(!port_native_arena_tail(0x1001, 0x1100, 0xff)); /* alignment consumes a byte */
    assert(!port_native_arena_tail(0x1000, 0x1000, 1));
    assert(!port_native_arena_tail(0x1000, 0x1100, SIZE_MAX));
    assert(port_native_arena_span(0x1000, 0x1200, 0x1100, 0x100));
    assert(!port_native_arena_span(0x1000, 0x1200, 0x1100, 0x101));
    assert(!port_native_arena_span(0x1000, 0x1200, 0x0fff, 1));
    assert(!port_native_arena_span(0x1000, 0x1200, 0x1201, 0));
    return 0;
}
