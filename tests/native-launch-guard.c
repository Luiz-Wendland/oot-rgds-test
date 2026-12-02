#include "launch_guard.h"
#include <errno.h>
#include <fcntl.h>
#include <signal.h>
#include <sys/wait.h>
#include <unistd.h>

int main(void) {
    int ready[2];
    ssize_t n;
    int status;
    char byte;
    pid_t child;
    if (pipe(ready) || (child = fork()) < 0) return 1;
    if (!child) {
        close(ready[0]);
        int fd = rgds_launch_claim();
        int flags = fd < 0 ? -1 : fcntl(fd, F_GETFD);
        if (flags < 0 || !(flags & FD_CLOEXEC)) _exit(2);
        if (write(ready[1], "1", 1) != 1) _exit(3);
        for (;;) pause();
    }
    close(ready[1]);
    n = read(ready[0], &byte, 1);
    close(ready[0]);
    int fd = rgds_launch_claim();
    int busy = fd < 0 && errno == EWOULDBLOCK;
    if (fd >= 0) close(fd);
    if (kill(child, SIGKILL) || waitpid(child, &status, 0) < 0) return 4;
    if (n != 1 || byte != '1' || !busy || !WIFSIGNALED(status)) return 5;
    fd = rgds_launch_claim();
    if (fd < 0) return 6;
    close(fd);
    return 0;
}
