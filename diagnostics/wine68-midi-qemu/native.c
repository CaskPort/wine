#include <alsa/asoundlib.h>
#include <poll.h>
#include <stdio.h>
#include "cc.h"

/* Two actual kernel client IDs, not a memory loopback. Only controller data. */
static int receive(snd_seq_t *seq, int src, int sport, int dest, int dport,
                   const unsigned expected[3])
{
    struct pollfd pfd[16];
    snd_seq_event_t *event;
    int n = snd_seq_poll_descriptors_count(seq, POLLIN), tries;
    if (n < 1 || n > 16 || snd_seq_poll_descriptors(seq, pfd, n, POLLIN) != n) return 1;
    for (tries = 0; tries < 10; ++tries)
    {
        int ready = poll(pfd, n, 500);
        if (ready < 0) return 1;
        if (!ready) continue;
        if (snd_seq_event_input(seq, &event) < 0) return 1;
        if (event->type == SND_SEQ_EVENT_PORT_SUBSCRIBED ||
            event->type == SND_SEQ_EVENT_PORT_UNSUBSCRIBED) continue;
        break;
    }
    if (tries == 10) return 1;
    printf("native_rx type=%d src=%u:%u dest=%u:%u data=%u/%u/%d\n",
           event->type, event->source.client, event->source.port,
           event->dest.client, event->dest.port, event->data.control.channel,
           event->data.control.param, event->data.control.value);
    return !(event->type == SND_SEQ_EVENT_CONTROLLER &&
             event->source.client == src && event->source.port == sport &&
             event->dest.client == dest && event->dest.port == dport &&
             event->data.control.channel == expected[0] &&
             event->data.control.param == expected[1] &&
             event->data.control.value == (int)expected[2]);
}
static int send(snd_seq_t *seq, int port, const unsigned data[3])
{
    snd_seq_event_t ev;
    snd_seq_ev_clear(&ev);
    snd_seq_ev_set_source(&ev, port);
    snd_seq_ev_set_subs(&ev);
    snd_seq_ev_set_direct(&ev);
    snd_seq_ev_set_controller(&ev, data[0], data[1], data[2]);
    return snd_seq_event_output_direct(seq, &ev) < 0;
}
int main(void)
{
    snd_seq_t *a, *b;
    int ap, bp, ac, bc, rc;
    unsigned cap = SND_SEQ_PORT_CAP_READ | SND_SEQ_PORT_CAP_WRITE |
                   SND_SEQ_PORT_CAP_SUBS_READ | SND_SEQ_PORT_CAP_SUBS_WRITE;
    unsigned type = SND_SEQ_PORT_TYPE_MIDI_GENERIC | SND_SEQ_PORT_TYPE_APPLICATION;
    if (snd_seq_open(&a, "default", SND_SEQ_OPEN_DUPLEX, SND_SEQ_NONBLOCK) < 0 ||
        snd_seq_open(&b, "default", SND_SEQ_OPEN_DUPLEX, SND_SEQ_NONBLOCK) < 0) return 77;
    ap = snd_seq_create_simple_port(a,"NativeA",cap,type);
    bp = snd_seq_create_simple_port(b,"NativeB",cap,type);
    ac = snd_seq_client_id(a);
    bc = snd_seq_client_id(b);
    if (ap < 0 || bp < 0 || ac < 0 || bc < 0 || ac == bc ||
        snd_seq_connect_to(a,ap,bc,bp) < 0 || snd_seq_connect_to(b,bp,ac,ap) < 0) return 2;
    rc = send(a,ap,request) || receive(b,ac,ap,bc,bp,request) ||
         send(b,bp,reply) || receive(a,bc,bp,ac,ap,reply);
    snd_seq_close(a);
    snd_seq_close(b);
    if (rc) return 3;
    puts("NATIVE_ALSA_CC_PASS");
    return 0;
}
