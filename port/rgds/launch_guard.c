#define _GNU_SOURCE
#include "launch_guard.h"

#include <errno.h>
#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

/* Use the device's volatile filesystem, not the SD card. All cooperating
 * native ports use this same stable inode; never unlink it on shutdown. */
int rgds_launch_claim(void) {
    struct stat st;
    int saved;
    const int fd = open("/tmp/.rgds64-native-play-v1.lock",
                        O_CREAT | O_RDWR | O_CLOEXEC | O_NOFOLLOW | O_NONBLOCK, 0600);
    if (fd < 0) return -1;
    if (fstat(fd, &st) < 0) {
        saved = errno;
    } else if (!S_ISREG(st.st_mode) || st.st_nlink != 1 || st.st_uid != geteuid()) {
        saved = EINVAL;
    } else {
        if (flock(fd, LOCK_EX | LOCK_NB) == 0) return fd;
        saved = errno;
    }
    close(fd);
    errno = saved;
    return -1;
}
