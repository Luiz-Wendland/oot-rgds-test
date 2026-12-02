/* Page-isolated game state, only for the experimental static ARMHF build.
 * All guest addresses are still ordinary link-time addresses. The game may
 * migrate these pages to the bridge memfd before starting any threads.
 * Keep original __start_/__stop_ semantics (exclude trailing page padding). */
SECTIONS
{
    game_data ALIGN(4096) :
    {
        __start_game_data = .;
        *(game_data)
        __stop_game_data = .;
        . = ALIGN(4096);
        __rgds_zc_data_page_end = .;
    }
    game_bss ALIGN(4096) (NOLOAD) :
    {
        __start_game_bss = .;
        *(game_bss)
        __stop_game_bss = .;
        . = ALIGN(4096);
        __rgds_zc_bss_page_end = .;
    }
}
INSERT AFTER .bss;
