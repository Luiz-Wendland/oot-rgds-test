#ifndef OOT_RGDS_NATIVE_HARDWARE_H
#define OOT_RGDS_NATIVE_HARDWARE_H
#include <stddef.h>
typedef struct {
    char model[128],compatible[128],governor[64],available[256],cpus[64];
    long min_khz,max_khz,hw_max_khz,scaling_khz,measured_khz;
    int rgds;
} RgdsHardware;
typedef struct {char previous[64];int changed;} RgdsCpuLease;
/* root is empty in the game; a temporary fixture root in tests. */
int rgds_hardware_read(const char *root,RgdsHardware *out);
int rgds_hardware_performance(const char *root,RgdsCpuLease *lease);
int rgds_hardware_restore(const char *root,RgdsCpuLease *lease);
void rgds_native_hardware_start(void);
void rgds_native_hardware_report(void);
void rgds_native_hardware_stop(void);
#endif
