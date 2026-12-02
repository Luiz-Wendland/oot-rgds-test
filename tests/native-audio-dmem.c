/* Exercise the existing ADPCM command and its diagnostic on wrapped DMEM. */
#include "audio_hle.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>

int main(void) {
    static struct { int16_t samples[32]; uint32_t commands[4]; } ram;
    char report[512];
    const uint32_t commands[] = {
        0x08000000, 0x0ff00000, /* start output history 16 bytes before DMEM end */
        0x01000000, 0x00000010, /* ADPCM with saved predictor history, no new frames */
    };
    if (Port_AudioAddressWord(0x80401230u) != 0x80401230u || Port_AudioAddressWord(0x1230u) != 0x1230u)
        return 4;
    audio_hle_ram = (uint8_t*)&ram;
    ram.samples[8 + 10] = -27000; /* value written after wrap, near start of DMEM */
#ifdef TARGET_RGDS_LOCAL
    if (!audio_hle_configure_memory((uintptr_t)(&ram + 1))) return 3;
    memcpy(ram.commands, commands, sizeof commands);
    audio_hle_run(ram.commands, sizeof commands);
#else
    audio_hle_run(commands, sizeof commands);
#endif
    audio_hle_report(report, sizeof report);
    if (!strstr(report, "decodificado 27000,")) {
        fputs(report, stderr);
        return 1;
    }
    if (ram.samples[8 + 10] != -27000) return 2;
    return 0;
}
