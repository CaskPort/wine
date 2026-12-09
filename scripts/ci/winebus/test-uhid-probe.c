/* Pure transport tests. No /dev or kernel HID device is touched. */
#define main probe_main
#include "uhid-probe.c"
#undef main
#include <assert.h>
#include <sys/socket.h>

int main(void)
{
    struct uhid_event event;
    unsigned int type;
    unsigned char bad_prefix = 0;
    int pair[2];

    assert(socketpair(AF_UNIX, SOCK_SEQPACKET, 0, pair) == 0);
    event = (struct uhid_event){ .type = UHID_CREATE2 };
    assert(write_event(pair[0], &event) == 0);
    assert(read(pair[1], &event, sizeof(event)) == (ssize_t)sizeof(event));
    assert(event.type == UHID_CREATE2);

    /* Real kernel reads may return only the fixed-size event header. */
    type = UHID_OPEN;
    assert(write(pair[1], &type, sizeof(type)) == (ssize_t)sizeof(type));
    type = UHID_START;
    assert(write(pair[1], &type, sizeof(type)) == (ssize_t)sizeof(type));
    assert(wait_event(pair[0], UHID_START, 50) == 0);
    assert(wait_event(pair[0], UHID_STOP, 5) == -1 && errno == ETIMEDOUT);

    event = (struct uhid_event){ .type = UHID_DESTROY };
    assert(write_event(pair[0], &event) == 0);
    assert(read(pair[1], &event, sizeof(event)) == (ssize_t)sizeof(event));
    assert(event.type == UHID_DESTROY);
    type = UHID_STOP;
    assert(write(pair[1], &type, sizeof(type)) == (ssize_t)sizeof(type));
    assert(wait_event(pair[0], UHID_STOP, 50) == 0);

    assert(write(pair[1], &bad_prefix, 1) == 1);
    assert(wait_event(pair[0], UHID_START, 50) == -1 && errno == EPROTO);
    type = UHID_GET_REPORT;
    assert(write(pair[1], &type, sizeof(type)) == (ssize_t)sizeof(type));
    assert(wait_event(pair[0], UHID_START, 50) == -1 && errno == EPROTO);
    assert(unavailable(ENOENT) && unavailable(EPERM) && !unavailable(EINVAL));
    assert(close(pair[0]) == 0 && close(pair[1]) == 0);
    puts("UHID_PROBE_TRANSPORT_TEST status=PASS (synthetic only)");
    return 0;
}
