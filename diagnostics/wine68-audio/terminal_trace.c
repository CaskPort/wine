/* Diagnostic-only native libpulse observation. No extra PA request, no
 * replacement timing, no changes to playback operations or callbacks. */
#define _GNU_SOURCE
#include <pulse/stream.h>
#include <dlfcn.h>
#include <stdatomic.h>
#include <inttypes.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define MAX_ROWS 4096
static atomic_uint rows;
struct observation {
    uint32_t index;
    uint64_t monotonic_us;
    int valid, playing;
    int64_t read_index, write_index, age_us;
    uint64_t sink_us, transport_us;
};

static struct observation observe(pa_stream *s)
{
    struct observation o={.index=UINT32_MAX,.age_us=-1};
    struct timespec mono;
    struct timeval now;
    const pa_timing_info *t;
    if (!clock_gettime(CLOCK_MONOTONIC,&mono))
        o.monotonic_us=(uint64_t)mono.tv_sec*1000000+mono.tv_nsec/1000;
    if (pa_stream_get_state(s)!=PA_STREAM_READY) return o;
    o.index=pa_stream_get_index(s);
    if (!(t=pa_stream_get_timing_info(s))) return o;
    o.valid=!t->read_index_corrupt && !t->write_index_corrupt;
    o.playing=!!t->playing;
    o.read_index=t->read_index;
    o.write_index=t->write_index;
    o.sink_us=t->sink_usec;
    o.transport_us=t->transport_usec;
    if (!gettimeofday(&now,NULL))
        o.age_us=((int64_t)now.tv_sec-t->timestamp.tv_sec)*1000000+
                 ((int64_t)now.tv_usec-t->timestamp.tv_usec);
    return o;
}

static void receipt(const char *event,int64_t arg,int result,struct observation o)
{
    const char *path=getenv("CASKPORT_PA_TRACE");
    char line[384];
    unsigned n;
    int fd,len;
    if (!path || !*path) return;
    n=atomic_fetch_add_explicit(&rows,1,memory_order_relaxed);
    if (n>MAX_ROWS) return;
    if (n==MAX_ROWS) len=snprintf(line,sizeof line,"OVERFLOW %ld\n",(long)getpid());
    else len=snprintf(line,sizeof line,"%ld %" PRIu32 " %" PRIu64 " %s %" PRId64 " %d %d %d %" PRId64
                      " %" PRId64 " %" PRIu64 " %" PRIu64 " %" PRId64 "\n",
                      (long)getpid(),o.index,o.monotonic_us,event,arg,result,o.valid,o.playing,
                      o.read_index,o.write_index,o.sink_us,o.transport_us,o.age_us);
    if (len<=0 || len>=(int)sizeof line) return;
    fd=open(path,O_WRONLY|O_APPEND|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0) return;
    /* One append preserves row boundaries; a short write is a malformed
     * receipt and rejected by the independent parser. */
    (void)write(fd,line,(size_t)len);
    close(fd);
}

static void *real_symbol(const char *name)
{
    void *p=dlsym(RTLD_NEXT,name);
    if (!p) _exit(125);
    return p;
}

int pa_stream_write(pa_stream *s,const void *data,size_t nbytes,pa_free_cb_t cb,
                    int64_t offset,pa_seek_mode_t seek)
{
    __typeof__(&pa_stream_write) fn=real_symbol("pa_stream_write");
    int result=fn(s,data,nbytes,cb,offset,seek);
    receipt("write",(int64_t)nbytes,result,observe(s));
    return result;
}

pa_operation *pa_stream_cork(pa_stream *s,int yes,pa_stream_success_cb_t cb,void *data)
{
    __typeof__(&pa_stream_cork) fn=real_symbol("pa_stream_cork");
    struct observation o=observe(s);
    pa_operation *result=fn(s,yes,cb,data);
    receipt("cork",yes,result?0:-1,o);
    return result;
}

pa_operation *pa_stream_flush(pa_stream *s,pa_stream_success_cb_t cb,void *data)
{
    __typeof__(&pa_stream_flush) fn=real_symbol("pa_stream_flush");
    struct observation o=observe(s);
    pa_operation *result=fn(s,cb,data);
    receipt("flush",0,result?0:-1,o);
    return result;
}

pa_operation *pa_stream_drain(pa_stream *s,pa_stream_success_cb_t cb,void *data)
{
    __typeof__(&pa_stream_drain) fn=real_symbol("pa_stream_drain");
    struct observation o=observe(s);
    pa_operation *result=fn(s,cb,data);
    receipt("drain",0,result?0:-1,o);
    return result;
}

int pa_stream_disconnect(pa_stream *s)
{
    __typeof__(&pa_stream_disconnect) fn=real_symbol("pa_stream_disconnect");
    struct observation o=observe(s);
    int result=fn(s);
    receipt("disconnect",0,result,o);
    return result;
}
