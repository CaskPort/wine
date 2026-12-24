#include <alsa/asoundlib.h>
#include <errno.h>
#include <poll.h>
#include <stdio.h>
#include <time.h>
#include "cc.h"

/* Two actual kernel client IDs, not a memory loopback. Only controller data. */
static void result(const char *operation, int rc)
{
    printf("%s rc=%d%s%s\n", operation, rc, rc < 0 ? " " : "",
           rc < 0 ? snd_strerror(rc) : "");
}
static long long now_ms(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) return -1;
    return 1000LL*t.tv_sec + t.tv_nsec/1000000;
}
/* See ALSA sequencer event API: event_input() fills its userspace buffer
 * from the kernel and returns one event, leaving records buffered. Always
 * try the nonblocking read first; poll only after -EAGAIN.
 * Return 0 on exact CC, 1 on specifically expected timeout, -1 on failure. */
static int receive(snd_seq_t *seq, int src, int sport, int dest, int dport,
                   const unsigned expected[3], unsigned sent_value, int timeout)
{
    struct pollfd pfd[16];
    snd_seq_event_t *event;
    int n = snd_seq_poll_descriptors_count(seq, POLLIN);
    long long deadline = now_ms() + (timeout ? 500 : 5000);
    result("descriptors_count", n);
    if (n < 1 || n > 16) return -1;
    int rc = snd_seq_poll_descriptors(seq, pfd, n, POLLIN);
    result("descriptors", rc);
    if (rc != n) return -1;
    for (int tries = 0; tries < 100; ++tries)
    {
        long long remain = deadline - now_ms();
        if (remain <= 0) break;
        event = NULL;
        rc = snd_seq_event_input(seq, &event);
        result("input", rc);
        if (rc == -EAGAIN)
        {
            unsigned short flags;
            rc = poll(pfd, n, (int)remain);
            printf("poll rc=%d errno=%d\n", rc, rc < 0 ? errno : 0);
            if (rc < 0 && errno == EINTR) continue;
            if (rc < 0) return -1;
            if (!rc) break;
            rc = snd_seq_poll_descriptors_revents(seq, pfd, n, &flags);
            result("poll_revents", rc);
            if (rc < 0 || !(flags & POLLIN) || (flags & (POLLERR|POLLHUP|POLLNVAL))) return -1;
            continue;
        }
        if (rc < 0 || !event) return -1;
        printf("input_buffer_remaining=%d event=%u\n", rc, event->type);
        if (event->type == SND_SEQ_EVENT_PORT_SUBSCRIBED ||
            event->type == SND_SEQ_EVENT_PORT_UNSUBSCRIBED) continue;
        if (event->type != SND_SEQ_EVENT_CONTROLLER) return -1;
        printf("native_rx src=%u:%u dest=%u:%u data=%u/%u/%d\n",
               event->source.client, event->source.port, event->dest.client,
               event->dest.port, event->data.control.channel,
               event->data.control.param, event->data.control.value);
        if (timeout || event->source.client != src || event->source.port != sport ||
            event->dest.client != dest || event->dest.port != dport ||
            event->data.control.channel != expected[0] ||
            event->data.control.param != expected[1] ||
            event->data.control.value != (int)sent_value) return -1;
        if (sent_value != expected[2])
        {
            puts("NATIVE_WRONG_VALUE_REJECTED");
            return 0;
        }
        return 0;
    }
    return timeout ? 1 : -1;
}
static int send_cc(snd_seq_t *seq, int port, int dest, int dport,
                   const unsigned data[3], unsigned value)
{
    snd_seq_event_t ev;
    snd_seq_ev_clear(&ev);
    snd_seq_ev_set_source(&ev, port);
    if (dest < 0) snd_seq_ev_set_subs(&ev);
    else snd_seq_ev_set_dest(&ev, dest, dport);
    snd_seq_ev_set_direct(&ev);
    snd_seq_ev_set_controller(&ev, data[0], data[1], value);
    int rc = snd_seq_event_output_direct(seq, &ev);
    result(dest < 0 ? "send_subscribers" : "send_direct", rc);
    printf("native_tx src=%d:%d dest=%d:%d data=%u/%u/%u\n",
           snd_seq_client_id(seq), port, dest, dport, data[0], data[1], value);
    return rc <= 0;
}
#define REQUIRE_RC(expr) do { int error = (expr); result(#expr, error); if (error < 0) goto done; } while (0)
#define REQUIRE(expr) do { if (!(expr)) { printf("FAIL: %s\n", #expr); goto done; } } while (0)
int main(void)
{
    snd_seq_t *a = NULL, *b = NULL;
    int ap, bp, ac, bc, rc = 3;
    unsigned cap = SND_SEQ_PORT_CAP_READ | SND_SEQ_PORT_CAP_WRITE |
                   SND_SEQ_PORT_CAP_SUBS_READ | SND_SEQ_PORT_CAP_SUBS_WRITE;
    unsigned type = SND_SEQ_PORT_TYPE_MIDI_GENERIC | SND_SEQ_PORT_TYPE_APPLICATION;
    setvbuf(stdout, NULL, _IONBF, 0);
    REQUIRE_RC(snd_seq_open(&a, "default", SND_SEQ_OPEN_DUPLEX, SND_SEQ_NONBLOCK));
    REQUIRE_RC(snd_seq_open(&b, "default", SND_SEQ_OPEN_DUPLEX, SND_SEQ_NONBLOCK));
    REQUIRE_RC(snd_seq_set_client_name(a, "Cask Native A"));
    REQUIRE_RC(snd_seq_set_client_name(b, "Cask Native B"));
    REQUIRE_RC(ap = snd_seq_create_simple_port(a,"NativeA",cap,type));
    REQUIRE_RC(bp = snd_seq_create_simple_port(b,"NativeB",cap,type));
    REQUIRE_RC(ac = snd_seq_client_id(a));
    REQUIRE_RC(bc = snd_seq_client_id(b));
    REQUIRE(ac != bc);

    /* Direct addressing before subscriptions separates kernel routing from
     * subscription behavior. Two sends before one receive also force batching. */
    REQUIRE(!send_cc(a,ap,bc,bp,request,request[2]));
    REQUIRE(!send_cc(a,ap,bc,bp,reply,reply[2]));
    REQUIRE(receive(b,ac,ap,bc,bp,request,request[2],0)==0);
    REQUIRE(receive(b,ac,ap,bc,bp,reply,reply[2],0)==0);
    REQUIRE(!send_cc(b,bp,ac,ap,reply,reply[2]));
    REQUIRE(receive(a,bc,bp,ac,ap,reply,reply[2],0)==0);
    puts("NATIVE_DIRECT_PASS");

    REQUIRE_RC(snd_seq_connect_to(a,ap,bc,bp));
    REQUIRE_RC(snd_seq_connect_to(b,bp,ac,ap));
    REQUIRE(!send_cc(a,ap,-1,-1,request,request[2]));
    REQUIRE(receive(b,ac,ap,bc,bp,request,request[2],0)==0);
    REQUIRE(!send_cc(b,bp,-1,-1,reply,reply[2]));
    REQUIRE(receive(a,bc,bp,ac,ap,reply,reply[2],0)==0);
    puts("NATIVE_SUBSCRIBED_PASS");

    /* Wrong value must arrive on the actual expected route but not match. */
    REQUIRE(!send_cc(b,bp,-1,-1,reply,reply[2]+1));
    REQUIRE(receive(a,bc,bp,ac,ap,reply,reply[2]+1,0)==0);
    REQUIRE_RC(snd_seq_disconnect_to(a,ap,bc,bp));
    REQUIRE(!send_cc(a,ap,-1,-1,request,request[2]));
    REQUIRE(receive(b,ac,ap,bc,bp,request,request[2],1)==1);
    puts("NATIVE_DISCONNECTED_NO_DELIVERY");
    puts("NATIVE_ALSA_CC_PASS");
    rc = 0;
done:
    if (a) snd_seq_close(a);
    if (b) snd_seq_close(b);
    return rc;
}
