/* Unit test of observer sequencing only; deliberately no ALSA device access. */
#include <assert.h>
#define main native_observer_main
#define snd_seq_event_input mock_event_input
#define snd_seq_poll_descriptors_count mock_descriptors_count
#define snd_seq_poll_descriptors mock_descriptors
#define snd_seq_poll_descriptors_revents mock_revents
#define poll mock_poll
#include "native.c"
#undef main

static snd_seq_event_t queue[2];
static int count, position, buffered, first_eagain, polls, fatal;
int mock_descriptors_count(snd_seq_t *seq, short events)
{
    (void)seq; (void)events; return 1;
}
int mock_descriptors(snd_seq_t *seq, struct pollfd *pfds, unsigned int space, short events)
{
    (void)seq; (void)events; assert(space == 1); pfds[0].fd = 100; return 1;
}
int mock_revents(snd_seq_t *seq, struct pollfd *pfds, unsigned int nfds, unsigned short *flags)
{
    (void)seq; (void)pfds; assert(nfds == 1); *flags = POLLIN; return 0;
}
int mock_poll(struct pollfd *pfds, nfds_t n, int timeout)
{
    (void)pfds; assert(n == 1 && timeout > 0);
    ++polls;
    if (buffered || position == count) return 0;
    first_eagain = 0;
    return 1;
}
int mock_event_input(snd_seq_t *seq, snd_seq_event_t **event)
{
    (void)seq;
    if (fatal) return -ENOSPC;
    if (first_eagain || position == count) return -EAGAIN;
    buffered = 1;
    *event = &queue[position++];
    return (count-position)*(int)sizeof(**event);
}
static void reset(int notification, int wait, int value)
{
    memset(queue, 0, sizeof(queue));
    position = buffered = polls = fatal = 0;
    count = notification + 1;
    first_eagain = wait;
    if (notification) queue[0].type = SND_SEQ_EVENT_PORT_SUBSCRIBED;
    queue[notification].type = SND_SEQ_EVENT_CONTROLLER;
    queue[notification].source.client = 10;
    queue[notification].source.port = 1;
    queue[notification].dest.client = 11;
    queue[notification].dest.port = 2;
    queue[notification].data.control.channel = request[0];
    queue[notification].data.control.param = request[1];
    queue[notification].data.control.value = value;
}
int main(void)
{
    snd_seq_event_t *ev;
    struct pollfd pfd;
    /* Recreate the old observer's exact stale-FD failure after it consumes
     * subscription notification while another record remains in userspace. */
    reset(1,0,request[2]);
    assert(mock_poll(&pfd,1,500)==1);
    assert(mock_event_input(NULL,&ev)>0 && ev->type==SND_SEQ_EVENT_PORT_SUBSCRIBED);
    assert(mock_poll(&pfd,1,500)==0 && position<count);
    puts("OLD_POLL_FIRST_MISSES_BUFFERED_RECORD");
    reset(1,0,request[2]);
    assert(receive(NULL,10,1,11,2,request,request[2],0)==0);
    assert(polls==0 && position==count);
    reset(0,1,request[2]);
    assert(receive(NULL,10,1,11,2,request,request[2],0)==0);
    assert(polls==1);
    reset(0,0,request[2]+1);
    assert(receive(NULL,10,1,11,2,request,request[2]+1,0)==0);
    reset(0,0,request[2]+1);
    assert(receive(NULL,10,1,11,2,request,request[2],0)==-1);
    reset(0,0,request[2]);
    count=0;
    assert(receive(NULL,10,1,11,2,request,request[2],1)==1);
    reset(0,0,request[2]);
    fatal=1;
    assert(receive(NULL,10,1,11,2,request,request[2],0)==-1);
    puts("DRAIN_UNIT_CONTROLS_PASS 7/7");
    return 0;
}
