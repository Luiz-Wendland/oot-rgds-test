#define _POSIX_C_SOURCE 200809L
#include <alsa/asoundlib.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

/* stdin/stdout are the two directions of the same local socket. */
int main(void) {
    snd_pcm_t *pcm;
    int rc;
    for (int attempt = 0;; ++attempt) {
        rc = snd_pcm_open(&pcm, "default", SND_PCM_STREAM_PLAYBACK, SND_PCM_NONBLOCK);
        if (rc != -EBUSY && rc != -EAGAIN && rc != -EINTR) break;
        if (attempt == 29) break;
        nanosleep(&(struct timespec){ .tv_nsec = 100000000 }, NULL);
    }
    if (rc < 0) {
        fprintf(stderr, "ALSA bridge open: %s\n", snd_strerror(rc));
        return 1;
    }
    rc = snd_pcm_nonblock(pcm, 0);
    if (rc >= 0) {
        rc = snd_pcm_set_params(pcm, SND_PCM_FORMAT_S16_LE, SND_PCM_ACCESS_RW_INTERLEAVED,
                                2, 44100, 1, 60000);
    }
    if (rc < 0) {
        fprintf(stderr, "ALSA bridge setup: %s\n", snd_strerror(rc));
        snd_pcm_close(pcm);
        return 1;
    }
    if (write(STDOUT_FILENO, "R", 1) != 1) {
        snd_pcm_close(pcm);
        return 1;
    }
    int16_t block[1024];
    unsigned xruns = 0;
    size_t frames;
    while ((frames = fread(block, 2 * sizeof *block, 512, stdin)) != 0) {
        size_t offset = 0;
        while (offset < frames) {
            rc = snd_pcm_writei(pcm, block + offset * 2, frames - offset);
            if (rc < 0) {
                if (rc == -EPIPE) {
                    ++xruns;
                    (void)send(STDOUT_FILENO, "X", 1, MSG_DONTWAIT | MSG_NOSIGNAL);
                }
                if (snd_pcm_recover(pcm, rc, 1) < 0) {
                    fprintf(stderr, "ALSA bridge playback: %s\n", snd_strerror(rc));
                    snd_pcm_close(pcm);
                    return 1;
                }
            } else {
                offset += rc;
            }
        }
    }
    fprintf(stderr, "ALSA bridge: %u xruns\n", xruns);
    snd_pcm_close(pcm);
    return ferror(stdin) != 0;
}
