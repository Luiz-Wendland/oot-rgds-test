/* Exercise the existing ADPCM command and its diagnostic on wrapped DMEM. */
#include "audio_hle.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    static int16_t audio_ram[32];
    char report[512];
    const uint32_t commands[] = {
        0x08000000, 0x0ff00000, /* start output history 16 bytes before DMEM end */
        0x01000000, 0x00000010, /* ADPCM with saved predictor history, no new frames */
    };
    audio_hle_ram = (uint8_t*)audio_ram;
    audio_ram[8 + 10] = -27000; /* value written after wrap, near start of DMEM */
    audio_hle_run(commands, sizeof commands);
    audio_hle_report(report, sizeof report);
    if (!strstr(report, "decodificado 27000,")) {
        fputs(report, stderr);
        return 1;
    }
    if (audio_ram[8 + 10] != -27000) return 2;
    return 0;
}
