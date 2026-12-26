/* Lock/call boundary controls with exact statements extracted from Wine. */
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdint.h>

typedef int BOOL;
typedef int NTSTATUS;
#define TRUE 1
#define FALSE 0
#define STATUS_NOT_SUPPORTED 2
#define WARN(...) do { if (0) fprintf(stderr,__VA_ARGS__); } while(0)
struct media_type {int majortype,subtype;};
struct pin {bool active; struct media_type stream_mt;};
struct filter {
    bool streaming,flushing,read_flushing,demux_eof_idle,demux_read_active;
    unsigned int source_count,read_flush_generation;
    int streaming_cs,winedmo_demuxer;
};
static const int MEDIATYPE_Video=1;
static int read_idle_calls,eof_calls,generic_calls,read_calls,releases,partial_status,read_change;
static struct filter *active;
static void EnterCriticalSection(int *cs){assert(!*cs);*cs=1;}
static void LeaveCriticalSection(int *cs){assert(*cs);*cs=0;}
static int IsEqualGUID(int const *a,int const *b){return *a==*b;}
static BOOL dmo_parser_source_is_active(struct pin *p){return p->active;}
static BOOL winedmo_is_mpeg2_video_subtype(int const *sub){return *sub==2;}
static NTSTATUS winedmo_demuxer_seek_read_idle(int d,int64_t t)
{
    (void)d;(void)t;
    assert(active->streaming_cs&&active->flushing&&active->read_flushing&&!active->demux_read_active);
    ++read_idle_calls;return partial_status;
}
static NTSTATUS winedmo_demuxer_seek_eof_idle(int d,int64_t t)
{(void)d;(void)t;assert(!active->streaming_cs);++eof_calls;return 0;}
static NTSTATUS winedmo_demuxer_seek(int d,int64_t t)
{(void)d;(void)t;assert(!active->streaming_cs);++generic_calls;return 0;}
struct simple_buffer {int IMediaBuffer_iface;};
static void IMediaBuffer_Release(int *p){(void)p;++releases;}
static NTSTATUS winedmo_demuxer_read_with_timestamps(int d,unsigned *idx,int *out,unsigned *size,int *ts)
{
    (void)d;(void)idx;(void)out;(void)size;(void)ts;
    assert(!active->streaming_cs&&active->demux_read_active);
    ++read_calls;
    /* Simulated publication while the actual native call is in flight. */
    if(read_change){
        EnterCriticalSection(&active->streaming_cs);
        active->flushing=active->read_flushing=true;++active->read_flush_generation;
        LeaveCriticalSection(&active->streaming_cs);
    }
    return 0;
}
static int attempt_read(struct filter *filter,unsigned flush_generation)
{
    struct simple_buffer b={0},*sbuf=&b;
    unsigned stream_idx=0,needed_size=0;int output=0,timestamps=0,status;
    active=filter;
    do {
#include "pe-read.inc"
        return status==0;
    } while(0);
    return 0;
}
static void attempt_seek(struct filter *filter,struct pin *pin,int change)
{
    bool eof_idle,read_idle;
    unsigned seek_generation;
    int64_t seek_time=16400000;NTSTATUS status;
    active=filter;
    EnterCriticalSection(&filter->streaming_cs);
#include "pe-publish.inc"
    /* Simulate stop/Run/new seek or deactivated pin between publication
     * and acquiring the pin's flushing_cs. */
    switch(change){
        case 1:++filter->read_flush_generation;break;
        case 2:filter->streaming=false;break;
        case 3:filter->flushing=filter->read_flushing=false;break;
        case 4:filter->demux_read_active=true;break;
        case 5:filter->source_count=2;break;
        case 6:pin->active=false;break;
    }
#include "pe-seek.inc"
    assert(!filter->streaming_cs&&!status);
}
static struct filter fresh(void){return (struct filter){.streaming=true,.source_count=1,.read_flush_generation=5};}
static struct pin pin_fresh(void){return (struct pin){.active=true,.stream_mt={1,2}};}
static void counters(void){read_idle_calls=eof_calls=generic_calls=read_calls=releases=partial_status=read_change=0;}
int main(void)
{
    struct filter f;struct pin p;int i;
    counters();f=fresh();p=pin_fresh();
    attempt_seek(&f,&p,0);assert(read_idle_calls==1&&!generic_calls&&!eof_calls);
    counters();f=fresh();p=pin_fresh();partial_status=STATUS_NOT_SUPPORTED;
    attempt_seek(&f,&p,0);assert(read_idle_calls==1&&generic_calls==1&&!eof_calls);
    counters();f=fresh();p=pin_fresh();partial_status=3;
    attempt_seek(&f,&p,0);assert(read_idle_calls==1&&generic_calls==1&&!eof_calls);
    counters();f=fresh();p=pin_fresh();f.demux_eof_idle=true;
    attempt_seek(&f,&p,0);assert(!read_idle_calls&&!generic_calls&&eof_calls==1);
    for(i=0;i<7;i++){
        counters();f=fresh();p=pin_fresh();
        switch(i){
            case 0:f.demux_read_active=true;break;
            case 1:f.source_count=2;break;
            case 2:p.active=false;break;
            case 3:p.stream_mt.subtype=0;break;
            case 4:p.stream_mt.majortype=0;break;
            case 5:f.flushing=true;break;
            case 6:f.read_flushing=true;break;
        }
        attempt_seek(&f,&p,0);assert(!read_idle_calls&&generic_calls==1&&!eof_calls);
    }
    for(i=1;i<=6;i++){
        counters();f=fresh();p=pin_fresh();
        attempt_seek(&f,&p,i);assert(!read_idle_calls&&generic_calls==1&&!eof_calls);
    }
    for(i=0;i<4;i++){
        counters();f=fresh();
        if(i==0)f.streaming=false;
        if(i==1)f.flushing=true;
        if(i==2)f.read_flushing=true;
        assert(!attempt_read(&f,i==3?4:5)&&!read_calls&&releases==1&&!f.demux_read_active&&!f.streaming_cs);
    }
    counters();f=fresh();
    assert(attempt_read(&f,5)&&read_calls==1&&!releases&&!f.demux_read_active&&!f.streaming_cs);
    counters();f=fresh();read_change=1;
    assert(!attempt_read(&f,5)&&read_calls==1&&releases==1&&!f.demux_read_active&&!f.streaming_cs);
    assert(!attempt_read(&f,5)&&read_calls==1&&releases==2); /* old retry rejected */
    f.flushing=f.read_flushing=false;
    assert(!attempt_read(&f,5)&&read_calls==1&&releases==3); /* old generation after resume rejected */
    read_change=0;
    assert(attempt_read(&f,6)&&read_calls==2&&releases==3); /* new generation permitted */
    puts("PE source statements: lock, read/retry generation, overlap, publication, EOF and fallback controls PASS");
}
