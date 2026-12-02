#ifndef OOT_RGDS_DISPLAY_H
#define OOT_RGDS_DISPLAY_H

#include <stdint.h>

int rgds_display_open(void);
void rgds_display_present(const uint32_t *pixels, int width, int height, int game_frame);
unsigned rgds_display_game_frames(void);
int rgds_display_wait_vblank(void);
void rgds_display_close(void);

#endif
