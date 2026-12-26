/* Source-extracted old/new write-accounting regression. Transport and allocator errors injected. */
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t UINT32; typedef int32_t INT32; typedef int16_t INT16; typedef uint8_t UINT8;
typedef uint8_t BYTE; typedef int BOOL; typedef size_t SIZE_T;
#define FALSE 0
#define TRUE 1
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define TRACE(...) do{}while(0)
#define WARN(...) do{}while(0)
#define ERR(...) do{}while(0)
typedef enum {PA_SAMPLE_U8,PA_SAMPLE_ALAW,PA_SAMPLE_ULAW,PA_SAMPLE_S16LE,PA_SAMPLE_S16BE,PA_SAMPLE_FLOAT32LE,PA_SAMPLE_FLOAT32BE,PA_SAMPLE_S32LE,PA_SAMPLE_S32BE,PA_SAMPLE_S24LE,PA_SAMPLE_S24BE,PA_SAMPLE_S24_32LE,PA_SAMPLE_S24_32BE} pa_sample_format_t;
typedef enum {PA_SEEK_RELATIVE,PA_SEEK_ABSOLUTE,PA_SEEK_RELATIVE_ON_READ,PA_SEEK_RELATIVE_END} pa_seek_mode_t;
typedef struct ss {pa_sample_format_t format; unsigned int rate,channels;} pa_sample_spec;
struct pulse_stream {
    void *stream; BYTE *local_buffer,*render_scratch;
    SIZE_T render_scratch_bytes,real_bufsize_bytes,period_bytes,held_bytes,pa_held_bytes,lcl_offs_bytes,pa_offs_bytes;
    struct ss ss; float vol[32]; int just_underran,rebase_write_index,haptic;
    void *haptic_pcm,*locked_ptr,*timer_thread,*event,*tmp_buffer,*peek_buffer,*haptic_buffer,*haptic_alsa_path;
    int dataflow,started,pa_started,just_started,locked,valid,flags,please_quit;
    int packet_free_head,packet_filled_head;
    uint64_t timeline_start_period_time,timeline_start_stream_time,mmdev_period_usec;
    int64_t clock_written,clock_lastpos;
};
static size_t pa_frame_size(const struct ss *s)
{
    size_t sample=1;
    switch(s->format) {
    case PA_SAMPLE_S16LE: case PA_SAMPLE_S16BE:sample=2;break;
    case PA_SAMPLE_S24LE: case PA_SAMPLE_S24BE:sample=3;break;
    case PA_SAMPLE_FLOAT32LE: case PA_SAMPLE_FLOAT32BE: case PA_SAMPLE_S32LE: case PA_SAMPLE_S32BE: case PA_SAMPLE_S24_32LE: case PA_SAMPLE_S24_32BE:sample=4;break;
    default:break;
    }
    return sample*s->channels;
}
static unsigned haptic_writes;
static int pulse_stream_haptic(struct pulse_stream *s){return s->haptic;}
static void pulse_haptic_write(struct pulse_stream *s){(void)s;++haptic_writes;}
static UINT32 silence_buf_size=64;
static BYTE *silence_buf;
static size_t writable,accepted,offered;
static unsigned calls,failed_call,allocation_attempts;
static int allocation_fail;
static BYTE pcm[1024];
static pa_seek_mode_t seeks[16];
static unsigned char sizes[16];
static size_t pa_stream_writable_size(void *p){(void)p;return writable;}
static int pa_stream_write(void *p,const void *data,size_t n,void *cb,int64_t offset,pa_seek_mode_t mode)
{
    (void)p;assert(n>0 && n<=sizeof pcm-accepted && !cb && !offset && calls<16);
    seeks[calls]=mode;sizes[calls]=n;++calls;offered+=n;
    if(calls==failed_call)return -1;
    if(writable!=(size_t)-1){assert(n<=writable);writable-=n;}
    memcpy(pcm+accepted,data,n);accepted+=n;
    return 0;
}
static void *test_realloc(void *buf,size_t size)
{
    ++allocation_attempts;
    return allocation_fail?NULL:realloc(buf,size);
}
static void *test_calloc(size_t n,size_t size)
{
    ++allocation_attempts;
    return allocation_fail?NULL:calloc(n,size);
}
#include "mult.inc"
#include "silence.inc"
#include "old_write_buffer.inc"
#include "old_pulse_write.inc"
#define realloc test_realloc
#define calloc test_calloc
#include "new_write_buffer.inc"
#include "new_pulse_write.inc"
#undef calloc
#undef realloc
#include "timer_guard.inc"

/* Old lifecycle code is copied verbatim; only new release frees scratch. */
typedef int NTSTATUS,HRESULT;
#define STATUS_SUCCESS 0
#define S_OK 0
#define S_FALSE 1
#define E_FAIL (-1)
#define E_NOTIMPL (-2)
#define E_OUTOFMEMORY (-3)
#define AUDCLNT_E_DEVICE_INVALIDATED (-4)
#define AUDCLNT_E_NOT_STOPPED (-5)
#define AUDCLNT_E_BUFFER_OPERATION_PENDING (-6)
#define AUDCLNT_E_EVENTHANDLE_NOT_SET (-7)
#define AUDCLNT_STREAMFLAGS_EVENTCALLBACK 0x40000
#define eRender 0
#define SUCCEEDED(x) ((x)>=0)
#define MEM_RELEASE 0
#define PA_STREAM_IS_GOOD(x) ((x)!=0)
#define handle_get_stream(x) (x)
#define pulse_lock() do{}while(0)
#define pulse_unlock() do{}while(0)
#define GetCurrentProcess() NULL
#define muldiv(n,m,d) ((n)*(m)/(d))
struct start_params {struct pulse_stream *stream; HRESULT result;};
struct stop_params {struct pulse_stream *stream; HRESULT result;};
struct reset_params {struct pulse_stream *stream; HRESULT result;};
struct set_sample_rate_params {struct pulse_stream *stream; unsigned rate; HRESULT result;};
struct release_stream_params {struct pulse_stream *stream;};
typedef struct {int entry;} ACPacket;
static unsigned cork_calls,flush_calls,rate_calls,period_calls,release_frees;
static int corked=1,op_fail;
static void *freed_target;
static void *pulse_ml;
static BOOL pulse_stream_valid(struct pulse_stream *s){return s->valid;}
static BOOL pulse_stream_ready(struct pulse_stream *s){return s->valid;}
static BOOL pulse_haptic_refresh_path(struct pulse_stream *s){(void)s;abort();}
static void snd_pcm_drop(void *p){(void)p;abort();}
static void snd_pcm_prepare(void *p){(void)p;abort();}
static void snd_pcm_close(void *p){(void)p;abort();}
static void pulse_op_cb(void *s,int success,void *p){(void)s;*(int*)p=success;}
static void *pa_stream_cork(void *s,int yes,void(*cb)(void*,int,void*),void *result){
    ++cork_calls;if(!op_fail)corked=yes;cb(s,!op_fail,result);return result;
}
static void *pa_stream_flush(void *s,void(*cb)(void*,int,void*),void *result){++flush_calls;cb(s,!op_fail,result);return result;}
static void *pa_stream_update_sample_rate(void *s,unsigned rate,void(*cb)(void*,int,void*),void *result){assert(rate==44100);++rate_calls;cb(s,!op_fail,result);return result;}
static int wait_pa_operation_complete(void *op){return op!=NULL;}
static int pa_stream_is_corked(void *s){(void)s;return corked;}
static void pulse_add_stream_to_period(struct pulse_stream *s){(void)s;++period_calls;}
static void list_add_tail(int *p,int *q){(void)p;(void)q;abort();}
static void list_move_tail(int *p,int *q){(void)p;(void)q;abort();}
static int pa_stream_get_state(void *s){(void)s;return 0;}
static void pa_stream_disconnect(void *s){(void)s;abort();}
static void pa_stream_unref(void *s){(void)s;abort();}
static void pulse_cond_wait(void){abort();}
static void remove_stream_from_period(struct pulse_stream *s){(void)s;}
static void NtWaitForSingleObject(void *a,int b,void *c){(void)a;(void)b;(void)c;abort();}
static void NtClose(void *p){(void)p;abort();}
static void NtFreeVirtualMemory(void *p,void **b,SIZE_T *size,int type){(void)p;(void)b;(void)size;(void)type;abort();}
static void tracking_free(void *p){if(p==freed_target)++release_frees;free(p);}
#include "start.inc"
#include "stop.inc"
#include "reset.inc"
#include "rate.inc"
#define free tracking_free
#include "release.inc"
#undef free

static void clean(void)
{
    writable=accepted=offered=calls=failed_call=allocation_attempts=allocation_fail=haptic_writes=0;
    memset(pcm,0,sizeof pcm);memset(seeks,0,sizeof seeks);memset(sizes,0,sizeof sizes);
    free(silence_buf);silence_buf=NULL;silence_buf_size=64;
}
static struct pulse_stream fixture(BYTE *p,size_t total,size_t count,size_t start)
{
    struct pulse_stream s={.local_buffer=p,.real_bufsize_bytes=total,.period_bytes=count,
        .held_bytes=count,.pa_held_bytes=count,.pa_offs_bytes=start,.lcl_offs_bytes=start,
        .ss={PA_SAMPLE_S16LE,48000,2},.vol={0.5f,0.5f}};
    return s;
}
static void old_red(void)
{
    INT16 samples[]={10000,-10000,12000,-12000};
    struct pulse_stream s=fixture((BYTE*)samples,sizeof samples,sizeof samples,0);
    clean();writable=sizeof samples;failed_call=1;old_pulse_write(&s);timer_guard(&s);
    assert(accepted==0 && s.pa_held_bytes==0 && s.held_bytes==0 && s.pa_offs_bytes==0);
    assert(samples[0]==5000 && samples[1]==-5000);
    /* Replaying the failed original source manually demonstrates retry corruption. */
    assert(old_write_buffer(&s,(BYTE*)samples,sizeof samples)==0);
    assert(samples[0]==2500&&samples[1]==-2500);
    puts("OLD RED: failed write advances admission/retirement; retry attenuates twice");
}
static void new_failure_retry(void)
{
    INT16 samples[]={10000,-10000,12000,-12000},orig[4];
    memcpy(orig,samples,sizeof samples);struct pulse_stream s=fixture((BYTE*)samples,sizeof samples,sizeof samples,0);
    clean();writable=sizeof samples;failed_call=1;s.rebase_write_index=1;new_pulse_write(&s);timer_guard(&s);
    assert(accepted==0&&s.pa_held_bytes==sizeof samples&&s.held_bytes==sizeof samples&&s.pa_offs_bytes==0);
    assert(!memcmp(samples,orig,sizeof samples)&&s.rebase_write_index&&calls==1&&seeks[0]==PA_SEEK_RELATIVE_ON_READ);
    new_pulse_write(&s);timer_guard(&s);
    INT16 expected[]={5000,-5000,6000,-6000};
    assert(accepted==sizeof samples&&s.pa_held_bytes==0&&s.held_bytes==0&&s.pa_offs_bytes==0&&calls==2);
    assert(!memcmp(pcm,expected,sizeof expected)&&!memcmp(samples,orig,sizeof samples)&&!s.rebase_write_index&&seeks[1]==PA_SEEK_RELATIVE_ON_READ);
    assert(allocation_attempts==1);free(s.render_scratch);
    puts("PASS first failed write retains pending/raw and rebase; retry accepted once");
}
static void wrap(unsigned failure)
{
    INT16 samples[]={10000,-10000,12000,-12000,14000,-14000,16000,-16000},orig[8];
    memcpy(orig,samples,sizeof samples);struct pulse_stream s=fixture((BYTE*)samples,sizeof samples,12,12);
    clean();writable=12;failed_call=failure;s.rebase_write_index=1;
    new_pulse_write(&s);timer_guard(&s);
    if(failure==1){assert(calls==1&&accepted==0&&s.pa_offs_bytes==12&&s.pa_held_bytes==12&&s.held_bytes==12&&s.rebase_write_index);}
    else {assert(calls==2&&accepted==4&&s.pa_offs_bytes==0&&s.pa_held_bytes==8&&s.held_bytes==8&&!s.rebase_write_index);}
    new_pulse_write(&s);timer_guard(&s);
    INT16 expected[]={8000,-8000,5000,-5000,6000,-6000};
    assert(accepted==12&&s.pa_held_bytes==0&&s.held_bytes==0&&s.pa_offs_bytes==8&&!memcmp(pcm,expected,12)&&!memcmp(samples,orig,sizeof samples));
    assert(calls==3&&seeks[0]==PA_SEEK_RELATIVE_ON_READ&&seeks[2]==PA_SEEK_RELATIVE);
    assert(failure==1?seeks[1]==PA_SEEK_RELATIVE_ON_READ:seeks[1]==PA_SEEK_RELATIVE);
    free(s.render_scratch);printf("PASS wrap failure at chunk%u, exact ordered recovery\n",failure);
}
static void oom(void)
{
    INT16 samples[]={10000,-10000,12000,-12000};struct pulse_stream s=fixture((BYTE*)samples,sizeof samples,sizeof samples,0);
    clean();writable=sizeof samples;allocation_fail=1;new_pulse_write(&s);timer_guard(&s);
    assert(!calls&&s.held_bytes==sizeof samples&&s.pa_held_bytes==sizeof samples&&!s.render_scratch&&!s.render_scratch_bytes&&samples[0]==10000);
    allocation_fail=0;writable=4;new_pulse_write(&s);timer_guard(&s);
    assert(calls==1&&s.render_scratch_bytes==4&&s.pa_held_bytes==4&&s.held_bytes==4);
    BYTE *previous=s.render_scratch;
    /* Direct growth error preserves existing memory and pending source. */
    allocation_fail=1;assert(new_write_buffer(&s,(BYTE*)samples,sizeof samples)==-1);
    assert(s.render_scratch==previous&&s.render_scratch_bytes==4&&calls==1&&samples[0]==10000);
    allocation_fail=0;writable=4;new_pulse_write(&s);timer_guard(&s);
    assert(calls==2&&accepted==8&&allocation_attempts==3&&s.held_bytes==0&&s.pa_held_bytes==0);
    free(s.render_scratch);puts("PASS allocation failure and failed growth preserve buffer, retry works");
}
static void volume_change(void)
{
    INT16 samples[]={10000,-10000};struct pulse_stream s=fixture((BYTE*)samples,sizeof samples,sizeof samples,0);
    clean();writable=sizeof samples;failed_call=1;new_pulse_write(&s);
    s.vol[0]=s.vol[1]=0.25f;new_pulse_write(&s);
    INT16 v[2];memcpy(v,pcm,4);
    assert(v[0]==2500&&v[1]==-2500&&samples[0]==10000&&samples[1]==-10000);
    free(s.render_scratch);puts("PASS changed volume reprocesses original unsent samples");
}
static void success_format(pa_sample_format_t format,float v0,float v1)
{
    union { uint64_t align; BYTE x[32]; float f[8]; } original={0},old={0},new={0};
    struct pulse_stream s=fixture(new.x,32,0,0),r=s;
    s.ss.format=r.ss.format=format;
    size_t n=pa_frame_size(&s.ss)*3;
    for(size_t i=0;i<n;i++)original.x[i]=(i*37+19)&127;
    if(format==PA_SAMPLE_FLOAT32LE)for(unsigned i=0;i<6;i++)original.f[i]=(i-3.0f)/8;
    memcpy(old.x,original.x,n);memcpy(new.x,original.x,n);
    r.local_buffer=old.x;s.vol[0]=r.vol[0]=v0;s.vol[1]=r.vol[1]=v1;
    clean();writable=n;assert(old_write_buffer(&r,old.x,n)==0);BYTE expected[32];memcpy(expected,pcm,n);
    clean();writable=n;assert(new_write_buffer(&s,new.x,n)==0);
    assert(accepted==n&&!memcmp(pcm,expected,n)&&!memcmp(new.x,original.x,n));
    assert((!!s.render_scratch)==(v0!=1.0f||v1!=1.0f));free(s.render_scratch);
}
static void prebuffer_failure(void)
{
    INT16 samples[]={10000,-10000};struct pulse_stream s=fixture((BYTE*)samples,sizeof samples,sizeof samples,0);
    clean();writable=8;failed_call=1;s.just_underran=1;new_pulse_write(&s);timer_guard(&s);
    assert(calls==1&&!accepted&&s.just_underran&&s.held_bytes==4&&s.pa_held_bytes==4&&samples[0]==10000);
    new_pulse_write(&s);timer_guard(&s);
    assert(calls==3&&accepted==8&&!s.just_underran&&!s.held_bytes&&!s.pa_held_bytes&&!memcmp(pcm,"\0\0\0\0",4));
    free(s.render_scratch);puts("PASS failed underrun prebuffer does not consume application data");
}
static void writable_and_haptic(void)
{
    INT16 samples[]={10000,-10000};struct pulse_stream s=fixture((BYTE*)samples,sizeof samples,sizeof samples,0);
    clean();writable=(size_t)-1;new_pulse_write(&s);timer_guard(&s);
    assert(!calls&&s.held_bytes==4&&s.pa_held_bytes==4);
    s.haptic=1;new_pulse_write(&s);assert(haptic_writes==1&&!calls&&s.held_bytes==4);
    s.haptic=0;writable=0;new_pulse_write(&s);assert(!calls&&!allocation_attempts);
    puts("PASS writable error/zero and haptic routing");
}
static void silence_oom(void)
{
    INT16 samples[]={10000,-10000};struct pulse_stream s=fixture((BYTE*)samples,sizeof samples,sizeof samples,0);
    clean();writable=8;allocation_fail=1;s.just_underran=1;new_pulse_write(&s);timer_guard(&s);
    assert(!calls&&!silence_buf&&s.just_underran&&s.held_bytes==4&&s.pa_held_bytes==4);
    allocation_fail=0;new_pulse_write(&s);timer_guard(&s);
    assert(calls==2&&accepted==8&&!s.just_underran&&!s.held_bytes&&!s.pa_held_bytes&&silence_buf);
    BYTE *old=silence_buf;UINT32 old_size=silence_buf_size;
    s.just_underran=1;writable=old_size+4;allocation_fail=1;new_pulse_write(&s);
    assert(calls==2 && silence_buf==old && silence_buf_size==old_size && s.just_underran);
    free(s.render_scratch);puts("PASS silence allocation/growth failure preserves state and pending samples");
}
static void alignment_controls(void)
{
    INT16 samples[]={10000,-10000,12000,-12000};struct pulse_stream s=fixture((BYTE*)samples,sizeof samples,sizeof samples,0);
    clean();writable=1;new_pulse_write(&s);timer_guard(&s);
    assert(!calls&&!allocation_attempts&&s.held_bytes==8&&s.pa_held_bytes==8);
    writable=5;new_pulse_write(&s);timer_guard(&s);
    assert(calls==1&&accepted==4&&sizes[0]==4&&s.held_bytes==4&&s.pa_held_bytes==4);
    assert(new_write_buffer(&s,(BYTE*)samples,3)==-1&&calls==1&&samples[0]==10000);
    writable=4;new_pulse_write(&s);timer_guard(&s);
    assert(calls==2&&accepted==8&&s.held_bytes==0&&s.pa_held_bytes==0);
    free(s.render_scratch);puts("PASS fractional writable count not sent or transformed");
}
static void lifecycle_controls(void)
{
    INT16 samples[]={10000,-10000,12000,-12000};struct pulse_stream s=fixture((BYTE*)samples,8,8,0);
    clean();writable=8;failed_call=1;s.valid=1;s.clock_written=8;s.mmdev_period_usec=10000;
    s.started=1;corked=0;cork_calls=flush_calls=rate_calls=period_calls=0;op_fail=0;
    new_pulse_write(&s);timer_guard(&s);assert(s.held_bytes==8&&s.pa_held_bytes==8);
    BYTE *scratch=s.render_scratch;assert(scratch&&s.render_scratch_bytes==8);
    struct reset_params reset={.stream=&s};pulse_reset(&reset);assert(reset.result==AUDCLNT_E_NOT_STOPPED&&!flush_calls);
    struct stop_params stop={.stream=&s};pulse_stop(&stop);
    assert(stop.result==S_OK&&!s.started&&corked&&cork_calls==1&&!flush_calls&&s.pa_held_bytes==8&&s.render_scratch==scratch);
    struct start_params start={.stream=&s};pulse_start(&start);timer_guard(&s);
    assert(start.result==S_OK&&s.started&&!corked&&cork_calls==2&&period_calls==1&&accepted==8&&s.held_bytes==0&&s.pa_held_bytes==0&&s.render_scratch==scratch);
    pulse_stop(&stop);assert(stop.result==S_OK&&cork_calls==3);
    s.pa_held_bytes=s.held_bytes=8;s.clock_written=8;s.locked=1;
    pulse_reset(&reset);assert(reset.result==AUDCLNT_E_BUFFER_OPERATION_PENDING&&!flush_calls);
    s.locked=0;op_fail=1;pulse_reset(&reset);assert(flush_calls==1&&s.held_bytes==8&&s.pa_held_bytes==8&&s.render_scratch==scratch);
    op_fail=0;pulse_reset(&reset);assert(reset.result==S_OK&&flush_calls==2&&!s.held_bytes&&!s.pa_held_bytes&&!s.clock_written&&s.render_scratch==scratch);
    s.held_bytes=s.pa_held_bytes=8;s.clock_written=8;
    struct set_sample_rate_params rate={.stream=&s,.rate=44100};pulse_set_sample_rate(&rate);
    assert(rate.result==S_OK&&rate_calls==1&&flush_calls==3&&s.ss.rate==44100&&s.period_bytes==1764&&!s.held_bytes&&!s.pa_held_bytes&&!s.clock_written&&s.render_scratch==scratch);
    assert(!samples[0]&&!samples[1]);
    /* A new post-reset/rate payload overwrites scratch; stale scaled bytes cannot reappear. */
    samples[0]=6000;samples[1]=-6000;s.held_bytes=s.pa_held_bytes=4;writable=4;
    new_pulse_write(&s);assert(accepted==12 && s.render_scratch==scratch);
    INT16 tail[2];memcpy(tail,pcm+8,4);assert(tail[0]==3000&&tail[1]==-3000);
    /* Exercise actual release with independently owned scratch and no external handles. */
    struct pulse_stream *r=calloc(1,sizeof *r);assert(r);r->render_scratch=scratch;r->render_scratch_bytes=8;
    freed_target=scratch;release_frees=0;struct release_stream_params rel={.stream=r};pulse_release_stream(&rel);
    assert(release_frees==1);freed_target=NULL;
    puts("PASS source lifecycle Stop/Start, Reset, rate transition and exact scratch release");
}
int main(int argc,char **argv)
{
    if(argc==2&&!strcmp(argv[1],"old")){old_red();return 0;}
    new_failure_retry();wrap(1);wrap(2);oom();volume_change();prebuffer_failure();writable_and_haptic();silence_oom();alignment_controls();lifecycle_controls();
    for(int fmt=PA_SAMPLE_U8;fmt<=PA_SAMPLE_S24_32BE;fmt++){
        success_format(fmt,1,1);success_format(fmt,0,0);success_format(fmt,0.5,0.25);success_format(fmt,1,0);
    }
    clean();puts("PASS 52 success format/volume equivalence controls; no altered raw application ring");
    return 0;
}
