#include "performance.h"
#include "../miyoo/font8x16.h"

#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

int rgds_perf_overlay;
static unsigned rendered, render_us, interpolated, interp_us, logic, resolution;
static unsigned presented, repeated, dropped;
static uint64_t last_flip;
static unsigned intervals[128], count;
unsigned rgds_audio_underruns(void);
unsigned rgds_bridge_underruns(void);

void Port_RgdsLogicTick(void) {
    __atomic_add_fetch(&logic, 1, __ATOMIC_RELAXED);
}

void rgds_perf_render(double ms, int extra, int width, int height) {
    __atomic_add_fetch(&render_us, (unsigned)(ms * 1000), __ATOMIC_RELAXED);
    __atomic_add_fetch(&rendered, 1, __ATOMIC_RELAXED);
    if (extra) {
        __atomic_add_fetch(&interp_us, (unsigned)(ms * 1000), __ATOMIC_RELAXED);
        __atomic_add_fetch(&interpolated, 1, __ATOMIC_RELAXED);
    }
    __atomic_store_n(&resolution, ((unsigned)width << 16) | (unsigned)height, __ATOMIC_RELAXED);
}

void rgds_perf_flip(unsigned sec, unsigned usec, int game_frame) {
    if (!game_frame) {
        ++repeated;
        return;
    }
    uint64_t now = (uint64_t)sec * 1000000 + usec;
    ++presented;
    if (last_flip && now > last_flip && count < 128) intervals[count++] = now - last_flip;
    last_flip = now;
}

void rgds_perf_drop(unsigned n) {
    dropped += n;
}

static int compare_intervals(const void *a, const void *b) {
    unsigned x = *(const unsigned *)a, y = *(const unsigned *)b;
    return (x > y) - (x < y);
}

static long read_value(const char *path) {
    FILE *f = fopen(path, "r");
    long value = -1;
    if (f) {
        if (fscanf(f, "%ld", &value) != 1) value = -1;
        fclose(f);
    }
    return value;
}

static int cpu_usage(unsigned cpu, const unsigned long long *times) {
    static unsigned long long previous_total[4], previous_idle[4];
    unsigned long long total = 0;
    for (unsigned i = 0; i < 8; ++i) total += times[i];
    unsigned long long idle = times[3] + times[4];
    unsigned long long delta = total - previous_total[cpu];
    int usage = previous_total[cpu] && delta ? (int)(100 - (idle - previous_idle[cpu]) * 100 / delta) : -1;
    previous_total[cpu] = total;
    previous_idle[cpu] = idle;
    return usage;
}

static void overlay_text(uint32_t *page, int w, int h, int y, const char *line) {
    for (int i = 0; line[i] && 16 + i * 8 < w; ++i) {
        const unsigned char *glyph = font8x16[(unsigned char)line[i] - 32];
        for (int row = 0; row < 16; ++row) {
            uint32_t *dst = page + (size_t)(h - 1 - y - row) * w + w - 9 - i * 8;
            for (int col = 0; col < 8; ++col) dst[-col] = glyph[row] & (0x80 >> col) ? 0xf0f6ff : 0x101820;
        }
    }
}

void rgds_perf_draw(uint32_t *page, int w, int h) {
    static struct timespec previous;
    static unsigned last_drawn, last_render_us, last_interp, last_interp_us, last_logic, last_shown, last_repeat, last_drop;
    static char rows[8][96];
    struct timespec now;
    if (!rgds_perf_overlay) {
        previous.tv_sec = 0;
        count = 0;
        return;
    }
    clock_gettime(CLOCK_MONOTONIC, &now);
    double dt = (now.tv_sec - previous.tv_sec) + (now.tv_nsec - previous.tv_nsec) / 1e9;
    if (dt >= 0.5) {
        unsigned r = __atomic_load_n(&rendered, __ATOMIC_RELAXED);
        unsigned ru = __atomic_load_n(&render_us, __ATOMIC_RELAXED);
        unsigned i = __atomic_load_n(&interpolated, __ATOMIC_RELAXED);
        unsigned iu = __atomic_load_n(&interp_us, __ATOMIC_RELAXED);
        unsigned l = __atomic_load_n(&logic, __ATOMIC_RELAXED);
        unsigned res = __atomic_load_n(&resolution, __ATOMIC_RELAXED);
        double sum = 0, p95 = 0, p99 = 0;
        if (count) {
            qsort(intervals, count, sizeof intervals[0], compare_intervals);
            for (unsigned j = 0; j < count; ++j) sum += intervals[j];
            sum /= count * 1000.0;
            p95 = intervals[(count * 95 - 1) / 100] / 1000.0;
            p99 = intervals[(count * 99 - 1) / 100] / 1000.0;
        }
        snprintf(rows[0], sizeof rows[0], "OoT / RG DS  ARM32 NEON");
        snprintf(rows[1], sizeof rows[1], "Render %.1f  DRM %.1f FPS  Repeat %u  Drop %u",
                 (r - last_drawn) / dt, (presented - last_shown) / dt, repeated - last_repeat, dropped - last_drop);
        snprintf(rows[2], sizeof rows[2], "Logic %.1f Hz / %.0f%%   Internal %ux%u",
                 (l - last_logic) / dt, 5 * (l - last_logic) / dt, res >> 16, res & 65535);
        snprintf(rows[3], sizeof rows[3], "Render %.2f ms  Interpolated pass %.2f ms",
                 r == last_drawn ? 0 : (ru - last_render_us) / (1000.0 * (r - last_drawn)),
                 i == last_interp ? 0 : (iu - last_interp_us) / (1000.0 * (i - last_interp)));
        snprintf(rows[4], sizeof rows[4], "Frametime %.2f ms  p95 %.2f  p99 %.2f", sum, p95, p99);
        FILE *cpu_stats = fopen("/proc/stat", "r");
        int usage[4] = { -1, -1, -1, -1 };
        long mhz[4];
        char line[256];
        while (cpu_stats && fgets(line, sizeof line, cpu_stats)) {
            unsigned core;
            unsigned long long t[8];
            if (sscanf(line, "cpu%u %llu %llu %llu %llu %llu %llu %llu %llu",
                       &core, &t[0], &t[1], &t[2], &t[3], &t[4], &t[5], &t[6], &t[7]) == 9 && core < 4)
                usage[core] = cpu_usage(core, t);
        }
        if (cpu_stats) fclose(cpu_stats);
        for (unsigned j = 0; j < 4; ++j) {
            snprintf(line, sizeof line, "/sys/devices/system/cpu/cpu%u/cpufreq/scaling_cur_freq", j);
            mhz[j] = read_value(line) / 1000;
        }
        for (unsigned j = 0; j < 2; ++j) {
            unsigned a = j * 2, b = a + 1;
            snprintf(rows[5 + j], sizeof rows[5 + j], "CPU%u %d%% / %ld MHz  CPU%u %d%% / %ld MHz",
                     a, usage[a], mhz[a], b, usage[b], mhz[b]);
        }
        unsigned long rss = 0;
        FILE *ram = fopen("/proc/self/statm", "r");
        if (ram) {
            if (fscanf(ram, "%*u %lu", &rss) != 1) rss = 0;
            fclose(ram);
        }
        snprintf(rows[7], sizeof rows[7], "CPU %.1f C  RAM %.1f MiB  xruns direct %u / bridge %u",
                 read_value("/sys/class/thermal/thermal_zone0/temp") / 1000.0,
                 rss * (double)sysconf(_SC_PAGESIZE) / 1048576.0,
                 rgds_audio_underruns(), rgds_bridge_underruns());
        count = 0;
        previous = now;
        last_drawn = r; last_render_us = ru; last_interp = i; last_interp_us = iu;
        last_logic = l; last_shown = presented; last_repeat = repeated; last_drop = dropped;
    }
    for (int i = 0; i < 8; ++i) overlay_text(page, w, h, 8 + i * 17, rows[i]);
}
