/* Reuse the exact admission test model, real extracted Wine source
 * functions, and explicitly simulated host acceptance/consumption. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wreturn-type"
#define main admission_control_main
#include "test.c"
#undef main
#pragma GCC diagnostic pop

struct terminal_device {
    WAVEHDR *first;
    struct pulse_stream *client;
    int stopped;
    UINT64 last_clock_pos;
};

static HRESULT IAudioClient_Stop(struct pulse_stream *s)
{
    struct stop_params p={.stream=s};pulse_stop(&p);return p.result;
}
static HRESULT IAudioClient_Reset(struct pulse_stream *s)
{
    struct reset_params p={.stream=s};pulse_reset(&p);return p.result;
}
static void empty_push(struct terminal_device *device)
{
#include "wod_empty.inc"
exit:;
}
static void close_stop(struct terminal_device *device)
{
#include "winmm_close_stop.inc"
}
static int pa_live,disconnects,unrefs,pending_dropped;
static int *pulse_ml;
#define PA_STREAM_IS_GOOD(s) (s)
static int pa_stream_get_state(void *s){(void)s;return pa_live;}
static void pa_stream_disconnect(void *s)
{
    (void)s;assert(pa_live);pa_live=0;disconnects++;
    assert(accepted>=consumed);pending_dropped+=(int)(accepted-consumed);
}
static void pa_cond_impossible(void){abort();}
#define pulse_cond_wait() pa_cond_impossible()
static void pa_stream_unref(void *s){(void)s;assert(!pa_live);unrefs++;}
static void released(struct pulse_stream *stream)
{
#include "pulse_disconnect.inc"
}
static void one(int holding,int auto_stop)
{
    BYTE buf[3840]={0};
    struct pulse_stream s={.stream=buf,.local_buffer=buf,.period_bytes=1920,
        .held_bytes=1920,.pa_held_bytes=1920,.real_bufsize_bytes=sizeof buf,
        .clock_written=1920,.valid=1,.started=1,.dataflow=eRender};
    WAVEHDR h={.dwBufferLength=1920};
    WINMM_Device w={.clock=&s,.first=&h,.samples_per_sec=48000};
    struct terminal_device d={.first=&h,.client=&s};
    cork_calls=flush_calls=disconnects=unrefs=pending_dropped=0;
    available=1920;accepted=0;consumed=0;write_fail=0;pa_live=1;
    admitted_candidate_timer(&s);
    assert(accepted==1920&&s.held_bytes==0&&s.pa_held_bytes==0);
    assert(WOD_MarkDoneHeaders(&w)==&h&&!w.first);
    d.first=w.first;d.last_clock_pos=w.last_clock_pos;
    /* Independent oracle: reported completion is not PA consumption. */
    if(holding)consumed=accepted;
    if(auto_stop)empty_push(&d);
    else close_stop(&d);
    assert(d.stopped&&cork_calls==1&&!s.started);
    assert(flush_calls==0); /* Reset skips flush when nominal held==0. */
    if(auto_stop)assert(!s.clock_written&&!d.last_clock_pos);
    released(&s);
    assert(disconnects==1&&unrefs==1);
    assert(pending_dropped==(holding?0:1920));
    printf("TERMINAL_CONTROL %s %s accepted=%zu actual_consumed_model=%zu dropped_model=%d cork=%d flush=%d\n",
        holding?"consumed":"pending",auto_stop?"auto-stop-reset":"close-stop",
        accepted,consumed,pending_dropped,cork_calls,flush_calls);
}
static void outstanding_header(void)
{
    BYTE buf[3840]={0};
    struct pulse_stream s={.stream=buf,.local_buffer=buf,.period_bytes=1920,
        .held_bytes=3840,.pa_held_bytes=3840,.real_bufsize_bytes=sizeof buf,
        .clock_written=3840,.valid=1,.started=1,.dataflow=eRender};
    WAVEHDR b={.dwBufferLength=1920},a={.dwBufferLength=1920,.lpNext=&b};
    WINMM_Device w={.clock=&s,.first=&a,.samples_per_sec=48000};
    struct terminal_device d={.first=&a,.client=&s};
    cork_calls=flush_calls=0;available=3840;accepted=consumed=0;write_fail=0;
    admitted_candidate_timer(&s);
    assert(WOD_MarkDoneHeaders(&w)==&a&&w.first==&b);
    d.first=w.first;empty_push(&d);
    assert(!d.stopped&&s.started&&cork_calls==0&&flush_calls==0);
    consumed=accepted; /* model only: second header leaves runway */
    admitted_candidate_timer(&s);
    assert(WOD_MarkDoneHeaders(&w)==&b&&!w.first);
    d.first=w.first;empty_push(&d);
    assert(d.stopped&&!s.started&&cork_calls==1);
    puts("TERMINAL_CONTROL outstanding_header_defers_auto_stop_model");
}
int main(void)
{
    one(0,0);one(0,1);one(1,0);one(1,1);outstanding_header();
    return 0;
}
