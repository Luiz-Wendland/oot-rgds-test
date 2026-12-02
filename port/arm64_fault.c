#define _GNU_SOURCE
#include "arm64_fault.h"

#if OOT_HAS_ARM64_FAULT_HANDLER || defined(OOT_ARM64_FAULT_HOST_TEST)
#include <errno.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <ucontext.h>
#include <unistd.h>

enum { FAULT_EXIT_STATUS = 139 };
static _Alignas(16) unsigned char fault_altstack[65536];

/* Local bounded integer formatting only: no stdio, locale, allocation, or
 * symbolization. There are no externally supplied strings in the record. */
static char *put_literal(char *dst, const char *s, size_t len)
{
    while (len--)
        *dst++ = *s++;
    return dst;
}

static char *put_int(char *dst, int value)
{
    unsigned n = (unsigned)value;
    if (value < 0) {
        *dst++ = '-';
        n = 0u - n;
    }
    unsigned scale = 1;
    for (unsigned m = n; m >= 10; m /= 10)
        scale *= 10;
    do {
        *dst++ = (char)('0' + n / scale);
        n %= scale;
        scale /= 10;
    } while (scale);
    return dst;
}

static char *put_hex(char *dst, uintptr_t value)
{
    static const char digits[] = "0123456789abcdef";
    *dst++ = '0';
    *dst++ = 'x';
    for (size_t n = sizeof value * 2; n; --n)
        *dst++ = digits[(value >> ((n - 1) * 4)) & 0xf];
    return dst;
}

static int has_fault_address(int sig, const siginfo_t *si)
{
    /* User-delivered signals and SIGABRT use a different siginfo union arm. */
    return si && si->si_code > 0 && si->si_code != SI_KERNEL &&
           (sig == SIGSEGV || sig == SIGBUS || sig == SIGILL || sig == SIGFPE);
}

static void on_arm64_fault(int sig, siginfo_t *si, void *ctx)
{
    /* The worst case is under 192 bytes, even with four full-width pointers.
     * Never dereference a reported address or the interrupted stack. */
    char line[224];
    char *p = line;
#define LIT(s) (p = put_literal(p, (s), sizeof(s) - 1))
    LIT("[oot-arm64-fault] sig=");
    p = put_int(p, sig);
    LIT(" code=");
    if (si)
        p = put_int(p, si->si_code);
    else
        *p++ = '-';
    LIT(" addr=");
    if (has_fault_address(sig, si))
        p = put_hex(p, (uintptr_t)si->si_addr);
    else
        *p++ = '-';
#if OOT_HAS_ARM64_FAULT_HANDLER
    if (ctx) {
        const ucontext_t *u = ctx;
        LIT(" pc=");
        p = put_hex(p, u->uc_mcontext.pc);
        LIT(" lr=");
        p = put_hex(p, u->uc_mcontext.regs[30]);
        LIT(" sp=");
        p = put_hex(p, u->uc_mcontext.sp);
    } else
#else
    (void)ctx;
#endif
    {
        LIT(" pc=- lr=- sp=-");
    }
    *p++ = '\n';
#undef LIT
    /* Best effort: one short write, no retry, then process exit. The official
     * launcher directs stderr to its private session log (a regular file). */
    (void)write(STDERR_FILENO, line, (size_t)(p - line));
    _exit(FAULT_EXIT_STATUS);
}

int oot_arm64_fault_install(void)
{
    const stack_t ss = {.ss_sp=fault_altstack, .ss_size=sizeof fault_altstack};
    int error = sigaltstack(&ss, NULL) == -1 ? errno : 0;
    struct sigaction sa = {.sa_sigaction=on_arm64_fault, .sa_flags=SA_SIGINFO | SA_ONSTACK};
    /* Block nested signals on this thread while logging (including SIGPIPE
     * from a closed diagnostic pipe). Other faulting threads still exit. */
    sigfillset(&sa.sa_mask);
    static const int fatal_signals[] = {SIGSEGV, SIGBUS, SIGFPE, SIGILL, SIGABRT};
    for (size_t i = 0; i < sizeof fatal_signals / sizeof *fatal_signals; ++i)
        if (sigaction(fatal_signals[i], &sa, NULL) == -1 && !error)
            error = errno;
    if (error) {
        errno = error;
        return -1;
    }
    return 0;
}
#endif
