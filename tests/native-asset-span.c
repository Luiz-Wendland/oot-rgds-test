#include "native_asset_span.h"
#include <assert.h>

int main(void) {
    uintptr_t read_at = 0;
    assert(port_native_frame_slice(0x800000, 0x810000, 0x48, 2, 122, &read_at));
    assert(read_at == 0x80013c);
    assert(port_native_frame_slice(0x8000, 0x8080, 0x40, 1, 32, &read_at));
    assert(read_at == 0x8060);
    assert(!port_native_frame_slice(0x8000, 0x8080, 0x40, 2, 32, &read_at));
    assert(!port_native_frame_slice(0x8000, 0x8080, 0x40, -1, 32, &read_at));
    assert(!port_native_frame_slice(0x8000, 0x8080, 0x100, 0, 32, &read_at));
    return 0;
}
