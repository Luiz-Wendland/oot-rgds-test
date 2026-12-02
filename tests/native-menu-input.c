#include "rgds/native_menu_input.h"
#include <stdio.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "line %d: %s\n", __LINE__, #x); return 1; } } while (0)

int main(void)
{
    OotNativeMenuInput s = {0};
    CHECK(!oot_native_menu_event(&s, 1, 1));
    CHECK(oot_native_menu_f_held(&s) && !oot_native_menu_eats_start(&s));
    CHECK(!oot_native_menu_event(&s, 1, 2));
    CHECK(oot_native_menu_event(&s, 0, 1));
    CHECK(oot_native_menu_eats_start(&s));
    CHECK(!oot_native_menu_event(&s, 0, 2));
    CHECK(!oot_native_menu_event(&s, 0, 0));
    CHECK(oot_native_menu_eats_start(&s)); /* until F also released */
    CHECK(!oot_native_menu_event(&s, 0, 1));
    CHECK(!oot_native_menu_event(&s, 1, 0));
    CHECK(!oot_native_menu_event(&s, 0, 0));
    CHECK(!oot_native_menu_eats_start(&s));
    CHECK(!oot_native_menu_event(&s, 0, 1)); /* standalone START */
    CHECK(!oot_native_menu_eats_start(&s));
    CHECK(oot_native_menu_event(&s, 1, 1)); /* reverse order */
    CHECK(!oot_native_menu_event(&s, 1, 0));
    CHECK(oot_native_menu_eats_start(&s));
    CHECK(!oot_native_menu_event(&s, 0, 0));
    CHECK(!oot_native_menu_eats_start(&s));
    puts("native OoT menu input passed");
    return 0;
}
