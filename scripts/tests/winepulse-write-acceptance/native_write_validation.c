/* Actual libpulse BADSTATE exercise of extracted Wine render write; no server. */
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pulse/mainloop.h>
#include <pulse/stream.h>
#include <pulse/context.h>
typedef uint32_t UINT32; typedef int32_t INT32; typedef int16_t INT16; typedef uint8_t UINT8;
typedef uint8_t BYTE; typedef int BOOL; typedef size_t SIZE_T;
#define FALSE 0
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define TRACE(...) do{}while(0)
#define WARN(...) do{}while(0)
struct pulse_stream {
    pa_stream *stream; BYTE *local_buffer,*render_scratch;
    SIZE_T render_scratch_bytes,real_bufsize_bytes,period_bytes,held_bytes,pa_held_bytes,lcl_offs_bytes,pa_offs_bytes;
    pa_sample_spec ss; float vol[32]; int just_underran,rebase_write_index;
};
static int pulse_stream_haptic(struct pulse_stream *s){(void)s;return 0;}
static void pulse_haptic_write(struct pulse_stream *s){(void)s;abort();}
static UINT32 silence_buf_size=64;
static BYTE *silence_buf;
#include "mult.inc"
#include "silence.inc"
#include "old_write_buffer.inc"
#include "old_pulse_write.inc"
#include "new_write_buffer.inc"
#include "new_pulse_write.inc"
#include "timer_guard.inc"

int main(void)
{
    pa_sample_spec ss={PA_SAMPLE_S16LE,48000,2};
    pa_mainloop *m=pa_mainloop_new();assert(m);
    pa_context *c=pa_context_new(pa_mainloop_get_api(m),"wine-write-validation-control");assert(c);
    pa_stream *p=pa_stream_new(c,"unconnected-control",&ss,NULL);assert(p);
    assert(pa_context_get_state(c)==PA_CONTEXT_UNCONNECTED && pa_stream_get_state(p)==PA_STREAM_UNCONNECTED);
    INT16 baseline[]={10000,-10000,12000,-12000},candidate[]={10000,-10000,12000,-12000};
    struct pulse_stream old={.stream=p,.local_buffer=(BYTE*)baseline,.real_bufsize_bytes=8,.period_bytes=8,
        .held_bytes=8,.pa_held_bytes=8,.ss=ss,.vol={0.5f,0.5f}};
    struct pulse_stream new=old;new.local_buffer=(BYTE*)candidate;
    assert(pa_stream_writable_size(p)==(size_t)-1 && pa_context_errno(c)==PA_ERR_BADSTATE);
    assert(pa_stream_write(p,baseline,sizeof baseline,NULL,0,PA_SEEK_RELATIVE)<0 && pa_context_errno(c)==PA_ERR_BADSTATE);
    old_pulse_write(&old);timer_guard(&old);
    assert(pa_context_errno(c)==PA_ERR_BADSTATE);
    assert(old.pa_held_bytes==0 && old.held_bytes==0 && baseline[0]==5000);
    new_pulse_write(&new);timer_guard(&new);
    assert(pa_context_errno(c)==PA_ERR_BADSTATE);
    assert(new.pa_held_bytes==8 && new.held_bytes==8 && candidate[0]==10000 && !new.render_scratch);
    /* A direct actual write call failing BADSTATE also leaves candidate raw bytes intact. */
    assert(new_write_buffer(&new,(BYTE*)candidate,8)<0 && pa_context_errno(c)==PA_ERR_BADSTATE);
    assert(candidate[0]==10000 && candidate[1]==-10000 && new.render_scratch_bytes==8);
    assert(new_write_buffer(&new,(BYTE*)candidate,8)<0 && candidate[0]==10000);
    free(new.render_scratch);free(silence_buf);
    pa_stream_unref(p);pa_context_unref(c);pa_mainloop_free(m);
    puts("REAL_LIBPULSE_BADSTATE: old retired 8 of 8 rejected bytes and scaled data; candidate retains 8 of 8, raw unchanged, repeated direct failure unchanged; deliberately unconnected test stream, not real Wine playback");
    return 0;
}
