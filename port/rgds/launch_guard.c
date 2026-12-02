#define _GNU_SOURCE
#include "launch_guard.h"

#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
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

/* Keep the old session, and refuse unusual paths (symlinks/devices).
 * The caller holds the device lock through rotation and all log writes. */
int rgds_launch_redirect_log(void) {
    const char* const path = "zc-session.log";
    struct stat st;
    int fd;
    if (lstat(path, &st) == 0) {
        char previous[] = "zc-session.previous.XXXXXX";
        if (!S_ISREG(st.st_mode)) {
            errno = EINVAL;
            return -1;
        }
        fd = mkstemp(previous);
        if (fd < 0) return -1;
        close(fd);
        if (rename(path, previous) < 0) {
            const int saved = errno;
            unlink(previous);
            errno = saved;
            return -1;
        }
    } else if (errno != ENOENT) {
        return -1;
    }
    fd = open(path, O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
    if (fd < 0) return -1;
    if (fd < 3) {
        const int high = fcntl(fd, F_DUPFD_CLOEXEC, 3);
        const int saved = errno;
        close(fd);
        if (high < 0) {
            errno = saved;
            return -1;
        }
        fd = high;
    }
    const int ok = dup2(fd, STDOUT_FILENO) >= 0 && dup2(fd, STDERR_FILENO) >= 0;
    const int saved = errno;
    close(fd);
    if (ok) return 0;
    errno = saved;
    return -1;
}
