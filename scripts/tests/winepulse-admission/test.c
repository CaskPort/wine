#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
typedef uint32_t UINT32;
typedef uint64_t UINT64;
typedef int64_t INT64;
typedef int NTSTATUS,HRESULT;
typedef int16_t INT16;
typedef unsigned char BYTE;
typedef struct { int64_t QuadPart; } LARGE_INTEGER;
#define TRUE 1
#define FALSE 0
#define eRender 0
#define eCapture 1
#define STATUS_SUCCESS 0
#define S_OK 0
#define S_FALSE 1
#define E_FAIL -2
#define SUCCEEDED(x) ((x)>=0)
#define AUDCLNT_E_NOT_STOPPED -3
#define AUDCLNT_E_BUFFER_OPERATION_PENDING -4
#define AUDCLNT_E_DEVICE_INVALIDATED (-1)
#define AUDCLNT_SHAREMODE_EXCLUSIVE 1
#define PA_SEEK_RELATIVE 0
#define WHDR_BEGINLOOP 4
#define WHDR_ENDLOOP 8
#define FAILED(x) ((x)<0)
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define TRACE(...) do{}while(0)
#define WARN(...) do{}while(0)
#define pulse_lock() do{}while(0)
#define pulse_unlock() do{}while(0)
#define NtQueryPerformanceCounter(a,b) ((void)(a),(void)(b))
#define pa_frame_size(a) ((void)(a),4)
struct pulse_stream {
    void *stream;
    BYTE *local_buffer;
    size_t period_bytes,held_bytes,pa_held_bytes,real_bufsize_bytes,lcl_offs_bytes,pa_offs_bytes;
    int ss,dataflow,share,just_underran,rebase_write_index;
    int valid,haptic,started,pa_started,locked;
    void *haptic_pcm,*locked_ptr;
    int packet_free_head,packet_filled_head;
    UINT64 timeline_start_period_time,timeline_start_stream_time;
    INT64 clock_written,clock_lastpos;
};
struct get_position_params {struct pulse_stream *stream;UINT64 *pos,*qpctime;int device,result;};
#define handle_get_stream(x) (x)
static int pulse_stream_valid(struct pulse_stream *s){return s->valid;}
static int pulse_stream_haptic(struct pulse_stream *s){return s->haptic;}
static size_t available,accepted,consumed;
static int write_fail;
static BYTE *silence_buf;
static size_t silence_buf_size;
static int haptic_writes;
static void pulse_haptic_write(struct pulse_stream *s){(void)s;haptic_writes++;}
static void pulse_read(struct pulse_stream *s){(void)s;abort();}
static size_t pa_stream_writable_size(void *s){(void)s;return available;}
static int pa_stream_write(void *s,const void *b,size_t n,void *cb,int64_t off,int seek){
    (void)s;(void)b;(void)cb;(void)off;(void)seek;
    if(write_fail)return -1;
    assert(n<=available);available-=n;accepted+=n;return 0;
}
/* Volume=unity fixture: actual write_buffer terminal call semantics.
 * No claim to test volume scaling or rebase behavior. */
static int write_buffer(struct pulse_stream *s,BYTE *b,UINT32 n){return n?pa_stream_write(s->stream,b,n,NULL,0,PA_SEEK_RELATIVE):0;}
#include "pulse_write.inc"
#include "pulse_position.inc"
struct stop_params {struct pulse_stream *stream;HRESULT result;};
struct reset_params {struct pulse_stream *stream;HRESULT result;};
typedef struct {int entry;} ACPacket;
static int cork_calls,flush_calls;
static int pulse_stream_ready(struct pulse_stream *s){return s->valid;}
static void snd_pcm_drop(void *p){(void)p;abort();}
static void snd_pcm_prepare(void *p){(void)p;abort();}
static void pulse_op_cb(void *s,int success,void *p){(void)s;*(int*)p=success;}
static void *pa_stream_cork(void *s,int yes,void(*cb)(void*,int,void*),void *result){
    assert(yes==1);cork_calls++;cb(s,1,result);return result;
}
static void *pa_stream_flush(void *s,void(*cb)(void*,int,void*),void *result){flush_calls++;cb(s,1,result);return result;}
static int wait_pa_operation_complete(void *op){return op!=NULL;}
static void list_add_tail(int *p,int *q){(void)p;(void)q;abort();}
static void list_move_tail(int *p,int *q){(void)p;(void)q;abort();}
#include "pulse_stop.inc"
#include "pulse_reset.inc"
static HRESULT IAudioClock_GetFrequency(struct pulse_stream *s,UINT64 *f){(void)s;*f=192000;return S_OK;}
static HRESULT IAudioClock_GetPosition(struct pulse_stream *s,UINT64 *v,void *stamp){
    struct get_position_params p={.stream=s,.pos=v,.qpctime=stamp};
    pulse_get_position(&p);return p.result;
}
typedef struct WAVEHDR {UINT32 dwBufferLength,dwFlags;struct WAVEHDR *lpNext;} WAVEHDR;
typedef struct {struct pulse_stream *clock;WAVEHDR *first,*loop_start;UINT32 loop_counter,samples_per_sec,remainder_frames;UINT64 last_clock_pos;} WINMM_Device;
static UINT32 WINMM_HeaderLenFrames(WINMM_Device *d,WAVEHDR *h){(void)d;return h->dwBufferLength/4;}
#include "wave_mark.inc"
static void original_timer(struct pulse_stream *stream){UINT32 adv_bytes;
#include "timer_original.inc"
}
static void admitted_candidate_timer(struct pulse_stream *stream){UINT32 adv_bytes;
#include "timer_admitted_candidate.inc"
}
typedef void(*timer_fn)(struct pulse_stream*);
static int scenario(const char *name,timer_fn timer,size_t writable,int fail,size_t played){
    BYTE buf[3840]={0};
    struct pulse_stream s={.local_buffer=buf,.period_bytes=1920,.held_bytes=1920,.pa_held_bytes=1920,
        .real_bufsize_bytes=sizeof buf,.clock_written=1920,.valid=1,.dataflow=eRender};
    WAVEHDR header={.dwBufferLength=1920};
    WINMM_Device d={.clock=&s,.first=&header,.samples_per_sec=48000};
    available=writable;accepted=0;write_fail=fail;consumed=played;
    timer(&s);
    UINT64 position=0;IAudioClock_GetPosition(&s,&position,NULL);
    int done=WOD_MarkDoneHeaders(&d)==&header;
    printf("%s accepted=%zu consumed_model=%zu local_held=%zu pa_pending=%zu logical_position=%llu header_done=%d\n",
           name,accepted,consumed,s.held_bytes,s.pa_held_bytes,(unsigned long long)position,done);
    return done;
}
static void partial(timer_fn timer,int guarded)
{
    BYTE buf[3840]={0};
    struct pulse_stream s={.local_buffer=buf,.period_bytes=1920,.held_bytes=3840,.pa_held_bytes=3840,
        .real_bufsize_bytes=sizeof buf,.clock_written=3840,.valid=1,.dataflow=eRender,.started=1,.pa_started=1};
    WAVEHDR header={.dwBufferLength=3840};
    WINMM_Device d={.clock=&s,.first=&header,.samples_per_sec=48000};
    accepted=0;available=960;write_fail=0;
    timer(&s);
    UINT64 position=0;IAudioClock_GetPosition(&s,&position,NULL);
    assert(accepted==960);
    assert(position==(guarded?960:1920));
    available=0;timer(&s);IAudioClock_GetPosition(&s,&position,NULL);
    assert(position==(guarded?960:3840));
    int done=WOD_MarkDoneHeaders(&d)==&header;
    assert(done==!guarded);
    printf("%s_PARTIAL_ADMISSION accepted=%zu logical_position=%llu done=%d\n",
        guarded?"CANDIDATE":"ORIGINAL",accepted,(unsigned long long)position,done);
    if(guarded){
        available=2880;timer(&s);IAudioClock_GetPosition(&s,&position,NULL);
        assert(accepted==3840&&position==2880&&!WOD_MarkDoneHeaders(&d));
        available=0;timer(&s);IAudioClock_GetPosition(&s,&position,NULL);
        assert(position==3840&&WOD_MarkDoneHeaders(&d)==&header);
        puts("CANDIDATE_PARTIAL_RECOVERY completed_after_admission");
    }
}
static void boundary_and_haptic_controls(void)
{
    BYTE buf[3840]={0};
    struct pulse_stream s={.local_buffer=buf,.period_bytes=960,.held_bytes=960,.pa_held_bytes=1920,
        .real_bufsize_bytes=sizeof buf,.clock_written=1920,.valid=1,.dataflow=eRender};
    available=0;accepted=0;write_fail=0;
    admitted_candidate_timer(&s);
    UINT64 position=0;IAudioClock_GetPosition(&s,&position,NULL);
    assert(s.held_bytes==960&&s.pa_held_bytes==1920&&position==960);
    puts("ADMISSION_SATURATING_SUBTRACTION_GUARD no_further_retirement_in_inconsistent_state");
    s.haptic=1;s.held_bytes=s.pa_held_bytes=1920;s.clock_written=1920;s.clock_lastpos=0;
    haptic_writes=0;admitted_candidate_timer(&s);
    assert(haptic_writes==1&&s.held_bytes==1920&&s.pa_held_bytes==1920);
    puts("HAPTIC_BRANCH_UNCHANGED model_write_called_without_nominal_retirement");
}
static void explicit_stop_reset(void)
{
    BYTE buf[3840]={0};
    struct pulse_stream s={.local_buffer=buf,.period_bytes=1920,.held_bytes=1920,.pa_held_bytes=1920,
        .real_bufsize_bytes=sizeof buf,.clock_written=1920,.valid=1,.dataflow=eRender,.started=1,.pa_started=1};
    available=0;accepted=0;write_fail=0;cork_calls=flush_calls=0;
    admitted_candidate_timer(&s);assert(s.held_bytes==1920&&s.pa_held_bytes==1920);
    struct reset_params r={.stream=&s};
    pulse_reset(&r);assert(r.result==AUDCLNT_E_NOT_STOPPED&&flush_calls==0);
    struct stop_params st={.stream=&s};
    pulse_stop(&st);assert(st.result==S_OK&&!s.started&&!s.pa_started&&cork_calls==1&&flush_calls==0);
    assert(s.held_bytes==1920&&s.pa_held_bytes==1920&&s.clock_written==1920&&accepted==0);
    pulse_stop(&st);assert(st.result==S_FALSE&&cork_calls==1);
    s.locked=1;pulse_reset(&r);assert(r.result==AUDCLNT_E_BUFFER_OPERATION_PENDING&&flush_calls==0);
    s.locked=0;pulse_reset(&r);
    assert(r.result==S_OK&&flush_calls==1&&s.held_bytes==0&&s.pa_held_bytes==0&&s.clock_written==0&&s.clock_lastpos==0);
    puts("CANDIDATE_EXPLICIT_STOP_CORKS_WITHOUT_DRAIN_RESET_REFUSES_RUNNING_LOCKED_THEN_FLUSHES");
}
static void actual_s16_volume(BYTE *buffer,UINT32 bytes)
{
    const float v[2]={0.5f,0.5f},*vol=v;
    UINT32 i,channels=2;
    BYTE *end=buffer+bytes;
#include "volume_s16.inc"
}
static void volume_retry_counterexample(void)
{
    INT16 pcm[2]={10000,-10000};
    actual_s16_volume((BYTE*)pcm,sizeof pcm);
    assert(pcm[0]==5000&&pcm[1]==-5000);
    actual_s16_volume((BYTE*)pcm,sizeof pcm);
    assert(pcm[0]==2500&&pcm[1]==-2500);
    puts("ACTUAL_S16_IN_PLACE_VOLUME_RETRY_COUNTEREXAMPLE 10000->5000->2500");
}
int main(void){
    assert(scenario("ORIGINAL_BACKPRESSURE",original_timer,0,0,0)==1);
    assert(scenario("ORIGINAL_ACCEPTED_NOT_CONSUMED",original_timer,1920,0,0)==1);
    assert(scenario("ORIGINAL_WRITE_ERROR",original_timer,1920,1,0)==1);
    assert(scenario("ORIGINAL_POSITIVE",original_timer,1920,0,1920)==1);
    assert(scenario("ADMITTED_GUARD_BACKPRESSURE",admitted_candidate_timer,0,0,0)==0);
    assert(scenario("ADMITTED_GUARD_ACCEPTED_NOT_CONSUMED",admitted_candidate_timer,1920,0,0)==1);
    assert(scenario("ADMITTED_GUARD_WRITE_ERROR",admitted_candidate_timer,1920,1,0)==1);
    assert(scenario("ADMITTED_GUARD_POSITIVE",admitted_candidate_timer,1920,0,1920)==1);
    partial(original_timer,0);partial(admitted_candidate_timer,1);
    boundary_and_haptic_controls();explicit_stop_reset();volume_retry_counterexample();
    puts("EXTRACTED_SOURCE_COUNTEREXAMPLES_PASS; ADMITTED_GUARD_INSUFFICIENT");
}
