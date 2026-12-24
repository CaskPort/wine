#include <alsa/asoundlib.h>
#include <errno.h>
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "cc.h"

/* Retain port presence before Wine initializes. 10s readiness + 240s
 * wineboot + 40s probe + 20s margin, independently capped by supervisor. */
#define PEER_WAIT_MS 310000
static long long monotonic_ms(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts) < 0) return -1;
    return 1000LL*ts.tv_sec + ts.tv_nsec/1000000;
}

int main(int argc, char **argv)
{
    snd_seq_t *seq = NULL;
    snd_seq_event_t *ev, outgoing;
    snd_seq_client_info_t *info;
    int status, port, client, num, wrong;
    unsigned short flags;
    const char *name;
    struct pollfd descriptors[16];
    long long start, deadline;

    if (argc != 2 || (strcmp(argv[1], "positive") &&
                      strcmp(argv[1], "negative") && strcmp(argv[1], "check"))) return 2;
    wrong = !strcmp(argv[1], "negative");
    status = snd_seq_open(&seq, "default", SND_SEQ_OPEN_DUPLEX, SND_SEQ_NONBLOCK);
    if (status < 0)
    {
        fprintf(stderr, "ALSA_OPEN_FAIL %d %s\n", status, snd_strerror(status));
        return 77;
    }
    if (!strcmp(argv[1], "check"))
    {
        snd_seq_close(seq);
        puts("ALSA_SEQ_AVAILABLE");
        return 0;
    }

    if (snd_seq_set_client_name(seq, "CaskMIDI") < 0) return 4;
    client = snd_seq_client_id(seq);
    port = snd_seq_create_simple_port(seq, "CaskLoop",
            SND_SEQ_PORT_CAP_READ | SND_SEQ_PORT_CAP_SUBS_READ |
            SND_SEQ_PORT_CAP_WRITE | SND_SEQ_PORT_CAP_SUBS_WRITE,
            SND_SEQ_PORT_TYPE_MIDI_GENERIC | SND_SEQ_PORT_TYPE_APPLICATION);
    if (client < 0 || port < 0) return 4;
    num = snd_seq_poll_descriptors_count(seq, POLLIN);
    if (num < 1 || num > 16 || snd_seq_poll_descriptors(seq, descriptors, num, POLLIN) != num)
        return 4;
    start = monotonic_ms();
    if (start < 0) return 5;
    deadline = start + PEER_WAIT_MS;
    printf("READY %d:%d\n", client, port);
    fflush(stdout);
    /* A separate supervisor bounds the wait even if unrelated events arrive. */
    for (;;)
    {
        long long now = monotonic_ms();
        if (now < 0 || now >= deadline)
        {
            fprintf(stderr,"PEER_DEADLINE_EXPIRED %dms\n",PEER_WAIT_MS);
            return 5;
        }
        /* ALSA may already have multiple events in its userspace input buffer.
         * Poll kernel descriptors only when the nonblocking read says EAGAIN. */
        ev = NULL;
        status = snd_seq_event_input(seq, &ev);
        if (status == -EAGAIN)
        {
            status = poll(descriptors, num, (int)(deadline-now));
            if (status < 0 && errno == EINTR) continue;
            if (status <= 0)
            {
                fprintf(stderr,"POLL_FAIL %d errno=%d\n",status,status<0?errno:0);
                return 5;
            }
            status = snd_seq_poll_descriptors_revents(seq, descriptors, num, &flags);
            if (status < 0 || !(flags & POLLIN) || (flags & (POLLERR|POLLHUP|POLLNVAL)))
            {
                fprintf(stderr,"REVENTS_FAIL %d\n",status);
                return 5;
            }
            continue;
        }
        if (status < 0 || !ev)
        {
            fprintf(stderr,"INPUT_FAIL %d %s\n",status,snd_strerror(status));
            return 5;
        }
        printf("INPUT type=%u remaining=%d\n",ev->type,status);
        fflush(stdout);
        if (ev->type != SND_SEQ_EVENT_CONTROLLER) continue;
        if (ev->source.client == client || ev->dest.client != client ||
            ev->dest.port != port || ev->data.control.channel != request[0] ||
            ev->data.control.param != request[1] ||
            ev->data.control.value != (int)request[2]) return 6;
        snd_seq_client_info_alloca(&info);
        if (snd_seq_get_any_client_info(seq, ev->source.client, info) < 0) return 6;
        name = snd_seq_client_info_get_name(info);
        if (!name || strcmp(name, "WINE midi driver")) return 6;
        printf("RX %d:%d %u/%u/%d\n", ev->source.client, ev->source.port,
               ev->data.control.channel, ev->data.control.param, ev->data.control.value);
        snd_seq_ev_clear(&outgoing);
        snd_seq_ev_set_source(&outgoing, port);
        snd_seq_ev_set_subs(&outgoing);
        snd_seq_ev_set_direct(&outgoing);
        snd_seq_ev_set_controller(&outgoing, reply[0], reply[1], reply[2] + wrong);
        status = snd_seq_event_output_direct(seq, &outgoing);
        if (status <= 0)
        {
            fprintf(stderr,"SEND_FAIL %d %s\n",status,snd_strerror(status));
            return 8;
        }
        printf("SEND_BYTES %d\n",status);
        printf("TX %u/%u/%u\n", reply[0], reply[1], reply[2] + wrong);
        fflush(stdout);
        /* Keep the native source registered until the WinMM probe closes. */
        while (getchar() != EOF) {}
        snd_seq_close(seq);
        return 0;
    }
}
