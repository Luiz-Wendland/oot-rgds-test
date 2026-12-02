#define _GNU_SOURCE
#include "arm64_fault.h"
#include <assert.h>
#include <inttypes.h>
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

static volatile sig_atomic_t got_usr2;
static void on_usr2(int sig) { got_usr2 = sig; }

#if OOT_HAS_ARM64_FAULT_HANDLER
extern const char oot_fault_fixture_instruction[];
#endif

static __attribute__((noinline)) void *access_guard(void *addr)
{
#if OOT_HAS_ARM64_FAULT_HANDLER
    __asm__ volatile(".global oot_fault_fixture_instruction\n"
                     "oot_fault_fixture_instruction:\n"
                     "str xzr, [%0]" :: "r"(addr) : "memory");
#else
    *(volatile unsigned char *)addr = 1;
#endif
    _exit(100);
}

static int run_case(char *record, size_t size, void *guard, int close_reader)
{
    int fds[2];
    assert(pipe(fds) == 0);
    if (close_reader)
        assert(close(fds[0]) == 0);
    const pid_t child = fork();
    assert(child >= 0);
    if (child == 0) {
        if (!close_reader)
            assert(close(fds[0]) == 0);
        assert(dup2(fds[1], STDERR_FILENO) == STDERR_FILENO);
        assert(close(fds[1]) == 0);
        assert(signal(SIGUSR2, on_usr2) != SIG_ERR);
        assert(oot_arm64_fault_install() == 0);
        assert(raise(SIGUSR2) == 0 && got_usr2 == SIGUSR2);
        if (guard) {
            /* Fatal process handlers also run on game worker threads; the
             * install-time alternate stack is intentionally main-only. */
            pthread_t thread;
            assert(pthread_create(&thread, NULL, access_guard, guard) == 0);
            assert(pthread_join(thread, NULL) == 0);
        } else {
            assert(raise(SIGABRT) == 0);
        }
        _exit(101);
    }
    assert(close(fds[1]) == 0);
    if (!close_reader) {
        size_t used = 0;
        for (;;) {
            const ssize_t n = read(fds[0], record + used, size - used - 1);
            assert(n >= 0);
            if (!n)
                break;
            used += (size_t)n;
            assert(used < size - 1);
        }
        assert(close(fds[0]) == 0);
        record[used] = 0;
        assert(used && strchr(record, '\n') == record + used - 1);
    }
    int status;
    assert(waitpid(child, &status, 0) == child);
    assert(WIFEXITED(status));
    return WEXITSTATUS(status);
}

int main(void)
{
    char line[256], addr[32];
    int sig, code;
    assert(run_case(line, sizeof line, NULL, 0) == 139);
    assert(sscanf(line, "[oot-arm64-fault] sig=%d code=%d", &sig, &code) == 2);
    assert(sig == SIGABRT && code <= 0 && strstr(line, " addr=- pc="));
    /* A closed diagnostic pipe cannot turn the preserved exit into SIGPIPE. */
    assert(run_case(line, sizeof line, NULL, 1) == 139);

    const long page = sysconf(_SC_PAGESIZE);
    assert(page > 0);
    void *guard = mmap(NULL, (size_t)page, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    assert(guard != MAP_FAILED);
    assert(run_case(line, sizeof line, guard, 0) == 139);
    assert(sscanf(line, "[oot-arm64-fault] sig=%d code=%d", &sig, &code) == 2);
    assert(sig == SIGSEGV && code == SEGV_ACCERR);
    snprintf(addr, sizeof addr, " addr=0x%0*" PRIxPTR " ",
        (int)(sizeof(uintptr_t) * 2), (uintptr_t)guard);
    assert(strstr(line, addr));
#if OOT_HAS_ARM64_FAULT_HANDLER
    uintptr_t pc, lr, sp;
    const char *reg = strstr(line, " pc=");
    assert(reg && sscanf(reg, " pc=0x%" SCNxPTR " lr=0x%" SCNxPTR " sp=0x%" SCNxPTR,
                         &pc, &lr, &sp) == 3);
    assert(pc == (uintptr_t)oot_fault_fixture_instruction);
    assert(lr && sp && !(sp & 15));
#else
    assert(strstr(line, " pc=- lr=- sp=-\n"));
#endif
    assert(munmap(guard, (size_t)page) == 0);
    puts("OoT signal record, worker fault, closed pipe, legacy status and unchanged SIGUSR2 passed");
    return 0;
}
