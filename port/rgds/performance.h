#ifndef OOT_RGDS_PERFORMANCE_H
#define OOT_RGDS_PERFORMANCE_H

#include <stdint.h>

extern int rgds_perf_overlay;
void rgds_perf_render(double ms, int interpolated, int width, int height);
void rgds_perf_flip(unsigned sec, unsigned usec, int game_frame);
void rgds_perf_drop(unsigned count);
void rgds_perf_draw(uint32_t *page, int width, int height);
void Port_RgdsLogicTick(void);

#endif
