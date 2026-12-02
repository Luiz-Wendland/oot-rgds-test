/* ROM-free check that the native route never invokes the old snapshot. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int port_ss_available(void);
void port_ss_init(const char *);
void port_ss_slot_request(int, int);
int port_ss_menu_op(void);
int port_ss_save(uint16_t, uint16_t);
int port_ss_save_slot(uint16_t, uint16_t);
int port_ss_load(int, uint16_t *, uint16_t *);
int port_ss_slot_info(int, long *);
int port_ss_slot_thumb(int, uint16_t *);
void port_ss_defer(int);
void port_ss_exit(uint16_t, uint16_t);

/* These would be called to build the legacy filesystem paths. A disabled
 * native backend must not discover paths, delete stale temps or change SRAM. */
const char *port_save_dir(void)
{
    abort();
}
int port_save_path(char *out, size_t len, const char *name)
{
    (void)out;
    (void)len;
    (void)name;
    abort();
}
static int quit_called;
void miyoo_quit(int status)
{
    assert(status == 0);
    ++quit_called;
}

int main(void)
{
    assert(!port_ss_available());
    port_ss_init("oot-guard-check");
    long ts = 123;
    uint16_t thumb = 456, main_seq = 11, sub_seq = 22;
    port_ss_slot_request(1, 0);
    assert(!port_ss_menu_op());
    assert(port_ss_save(0, 0) < 0 && port_ss_save_slot(0, 0) < 0);
    for (int op = 0; op <= 2; ++op)
        assert(port_ss_load(op, &main_seq, &sub_seq) < 0);
    assert(main_seq == 11 && sub_seq == 22);
    assert(!port_ss_slot_info(0, &ts) && ts == 123);
    assert(!port_ss_slot_thumb(0, &thumb) && thumb == 456);
    port_ss_defer(4);
    port_ss_exit(0, 0);
    assert(quit_called == 1);
    puts("native route cannot touch legacy snapshot files");
    return 0;
}
