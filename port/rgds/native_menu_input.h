#ifndef OOT_RGDS_NATIVE_MENU_INPUT_H
#define OOT_RGDS_NATIVE_MENU_INPUT_H

#include "rgds_menu.h"

/* Native ARM64 still uses the existing ZC menu protocol. Use the common
 * platform for just the chord/latch; it does not own the worker's UI state. */
typedef struct {
    RgdsMenu input;
    uint16_t held;
} OotNativeMenuInput;

static inline int oot_native_menu_event(OotNativeMenuInput *state, int is_f, int value)
{
    const uint16_t chord = RGDS_F | RGDS_START;
    const uint16_t bit = is_f ? RGDS_F : RGDS_START;
    if (value != 0 && value != 1)
        return 0;
    if (value)
        state->held |= bit;
    else
        state->held &= (uint16_t)~bit;
    const int was_latched = (state->input.release[0] & chord) == chord;
    state->input.page = RGDS_CLOSED; /* detect a chord without handling menu rows */
    rgds_menu_input(&state->input, 0, state->held);
    return !was_latched && state->input.page == RGDS_MAIN;
}

static inline int oot_native_menu_f_held(const OotNativeMenuInput *state)
{
    return (state->held & RGDS_F) != 0;
}

static inline int oot_native_menu_eats_start(const OotNativeMenuInput *state)
{
    /* The shared latch stays armed until both chord inputs are released. */
    return (state->input.release[0] & RGDS_START) != 0;
}

#endif
