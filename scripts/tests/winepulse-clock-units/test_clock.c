/* Exact source-extracted logical clock units, not physical hardware position. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stddef.h>
typedef uint64_t UINT64;typedef int64_t INT64;typedef int NTSTATUS,HRESULT;
typedef struct {INT64 QuadPart;} LARGE_INTEGER;
#define STATUS_SUCCESS 0
#define S_OK 0
#define AUDCLNT_E_DEVICE_INVALIDATED (-4)
#define AUDCLNT_SHAREMODE_EXCLUSIVE 1
#define AUDCLNT_SHAREMODE_SHARED 0
#define TRACE(...) do{}while(0)
#define pulse_lock() do{}while(0)
#define pulse_unlock() do{}while(0)
#define handle_get_stream(x) (x)
static INT64 stamp=100;
static void NtQueryPerformanceCounter(LARGE_INTEGER *s,void*p){assert(!p);s->QuadPart=++stamp;}
struct pulse_stream {INT64 clock_written,clock_lastpos;size_t held_bytes;int share,dataflow;void *stream,*haptic_alsa_path;struct{unsigned rate,frame;} ss;};
#define BOOL int
#define eRender 0
#define PA_STREAM_READY 1
static int pa_stream_get_state(void *p){return *(int*)p;}
static int ready=1;
static unsigned frame_size(const struct pulse_stream *s){assert(s->ss.frame>0);return s->ss.frame;}
#define pa_frame_size(ssptr) ((void)frame_size((const struct pulse_stream *)((const char *)(ssptr)-offsetof(struct pulse_stream,ss))), (ssptr)->frame)
#include "valid.inc"
struct get_position_params {struct pulse_stream *stream; UINT64 *pos,*qpctime; int device; HRESULT result;};
struct get_frequency_params {struct pulse_stream *stream;UINT64 *freq;HRESULT result;};
#include "old.inc"
#include "new.inc"
#include "frequency.inc"
typedef NTSTATUS (*getpos)(void*);
static UINT64 pos(getpos fn,struct pulse_stream *s,int device){UINT64 out=0,qpc=0;struct get_position_params p={.stream=s,.pos=&out,.qpctime=&qpc,.device=device};assert(fn(&p)==STATUS_SUCCESS&&p.result==S_OK&&qpc==(UINT64)stamp);return out;}
static UINT64 freq(struct pulse_stream *s){UINT64 out;struct get_frequency_params p={.stream=s,.freq=&out};assert(pulse_get_frequency(&p)==STATUS_SUCCESS&&p.result==S_OK);return out;}
static void old_red(void){struct pulse_stream s={.clock_written=576000,.held_bytes=0,.stream=&ready,.ss={48000,4}};
    assert(freq(&s)==192000);assert(pos(old_position,&s,0)==576000);
    UINT64 dev=pos(old_position,&s,1);assert(dev==576000&&dev!=144000);
    printf("OLD RED mixed shared position: stream=576000 bytes device=%llu frames expected=144000\n",(unsigned long long)dev);
    s.clock_lastpos=0;assert(pos(old_position,&s,1)==144000);assert(pos(old_position,&s,0)==576000);assert(pos(old_position,&s,1)==576000);
}
static void interleave(unsigned frame,int exclusive){struct pulse_stream s={.clock_written=1000*frame,.held_bytes=200*frame,.share=exclusive,.stream=&ready,.ss={44100,frame}};
    UINT64 initial=exclusive?800:800*frame;assert(freq(&s)==(exclusive?44100:44100*frame));
    assert(pos(new_position,&s,0)==initial);assert(pos(new_position,&s,1)==800);assert(pos(new_position,&s,0)==initial);
    s.held_bytes=100*frame;assert(pos(new_position,&s,1)==900);assert(pos(new_position,&s,0)==(exclusive?900:900*frame));
    /* Raw logical source rewinds; existing monotonic clamp never crosses units. */
    s.held_bytes=150*frame;assert(pos(new_position,&s,0)==(exclusive?900:900*frame));assert(pos(new_position,&s,1)==900);
    /* Explicit Stop/Start leaves logical counters unchanged; query order never changes them. */
    INT64 saved=s.clock_lastpos;assert(pos(new_position,&s,1)==900&&s.clock_lastpos==saved);assert(pos(new_position,&s,0)==(exclusive?900:900*frame));
    /* Actual unchanged Reset/rate assignments clear both counters (model invocation). */
    s.clock_lastpos=s.clock_written=0;s.held_bytes=0;assert(pos(new_position,&s,1)==0&&pos(new_position,&s,0)==0);
    s.ss.rate=48000;s.clock_written=10*frame;s.held_bytes=0;assert(freq(&s)==(exclusive?48000:48000*frame));assert(pos(new_position,&s,0)==(exclusive?10:10*frame));assert(pos(new_position,&s,1)==10);
}
static void controls(void){const unsigned sizes[]={1,2,3,4,6,8,12,16,24,32,64};for(unsigned i=0;i<sizeof sizes/sizeof *sizes;i++){interleave(sizes[i],0);interleave(sizes[i],1);}struct pulse_stream s={.stream=NULL,.ss={48000,0},.clock_lastpos=8};UINT64 out=111,qpc=222;struct get_position_params p={.stream=&s,.pos=&out,.qpctime=&qpc,.device=1};assert(new_position(&p)==STATUS_SUCCESS&&p.result==AUDCLNT_E_DEVICE_INVALIDATED&&out==111&&qpc==222&&s.clock_lastpos==8);puts("PASS shared/device and exclusive interleaving: 22 frame-width/mode controls, monotonic, reset/rate and invalidation");
    /* No multiplication or narrowing of the byte floor; largest representable valid signed counter. */
    struct pulse_stream huge={.clock_written=INT64_MAX,.held_bytes=0,.stream=&ready,.ss={48000,6}};
    assert(pos(new_position,&huge,0)==INT64_MAX&&pos(new_position,&huge,1)==(UINT64)INT64_MAX/6);
    huge.held_bytes=1;assert(pos(new_position,&huge,1)==(UINT64)INT64_MAX/6&&pos(new_position,&huge,0)==INT64_MAX);
    /* Haptic-valid path with no PA stream, current logical frame accounting only. */
    struct pulse_stream haptic={.clock_written=48000*8,.held_bytes=480*8,.haptic_alsa_path=(void*)1,.ss={48000,8}};
    assert(freq(&haptic)==384000&&pos(new_position,&haptic,0)==47520*8&&pos(new_position,&haptic,1)==47520);
    /* Existing negative capture raw arithmetic is intentionally not repaired by this unit-only patch. */
    struct pulse_stream cap={.clock_written=0,.held_bytes=1920,.stream=&ready,.dataflow=1,.ss={48000,4}},copy=cap;
    assert(pos(old_position,&cap,0)==UINT64_MAX-1919&&pos(new_position,&copy,0)==UINT64_MAX-1919);
    puts("PASS near-INT64_MAX no overflow/new multiplication, valid haptic logical conversion, invalid zero-width stream rejected; separate capture underflow remains");}
int main(int argc,char**argv){if(argc==2&&!strcmp(argv[1],"old")){old_red();return 0;}controls();return 0;}
