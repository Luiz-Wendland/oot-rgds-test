#ifndef PORT_RGDS_ZERO_COPY_H
#define PORT_RGDS_ZERO_COPY_H
#include <stdint.h>
#ifdef TARGET_RGDS_ZC
int rgds_zc_session_ok(void);
int rgds_zc_map_ram(uint32_t bytes);
int rgds_zc_prepare_statics(void);
int Port_ZcPauseFast(void);
void rgds_zc_ownership_failure(const char *stage);
void *Port_ZcJpegScratch(void);
void Port_ZcTraceScene(int scene,int room,int pause,unsigned frame);
int rgds_zc_start(uint32_t end);
int rgds_zc_fi_enabled(void);
int rgds_zc_want_fi(void);
int rgds_zc_menu_active(void);
#ifdef TARGET_RGDS_LOCAL
unsigned rgds_zc_menu_input(unsigned held);
#endif
void rgds_zc_menu_toggle(void);
void rgds_zc_menu_close(void);
void rgds_zc_menu_key(int key);
int rgds_zc_submit(const void *dl_ptr,uint32_t *commands);
void rgds_zc_vi(const void *framebuffer,int blank);
void rgds_zc_shutdown(void);
unsigned short rgds_zc_zread(const void *zram,int x,int y);
void Port_ZcDepthWords(const void *zram,const int xy[][2],unsigned count,unsigned short *out);
int Port_ZcDepthBatchEnabled(void);
/* Decomp CPU-access boundaries. The caller must wait for pending GFX
 * and sync before a partial CPU write, then invalidate after the write. */
void Port_ZcColorRead(const void *address,unsigned bytes);
void Port_ZcColorWritten(const void *address,unsigned bytes);
#endif
#endif
