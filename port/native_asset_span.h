#ifndef OOT_NATIVE_ASSET_SPAN_H
#define OOT_NATIVE_ASSET_SPAN_H
#include <stddef.h>
#include <stdint.h>

/* Link's frame arrays keep a fixed disk stride. Validate the relocated
 * partial read without deriving a pointer from the original ROM layout. */
static inline int port_native_frame_slice(uintptr_t start, uintptr_t end, uintptr_t offset,
                                          int frame, size_t stride, uintptr_t* vrom) {
    if (start >= end || frame < 0 || !stride) return 0;
    uintptr_t length = end - start;
    if (offset > length || stride > length - offset ||
        (uintptr_t)frame > (length - offset - stride) / stride) return 0;
    *vrom = start + offset + (uintptr_t)frame * stride;
    return 1;
}
#endif
