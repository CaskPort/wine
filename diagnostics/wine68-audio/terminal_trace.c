/* Diagnostic-only native libpulse observation. No extra PA request, no
 * replacement timing, no changes to playback operations or callbacks. */
#define _GNU_SOURCE
#include <pulse/stream.h>
#include <dlfcn.h>
#include <stdatomic.h>
#include <inttypes.h>
#include <fcntl.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#define MAX_ROWS 4096
static atomic_uint rows;
static atomic_bool receipt_failed;
struct observation {
    uintptr_t object;
    uint32_t index;
    int state;
    uint64_t monotonic_us;
    int valid, playing;
    int64_t read_index, write_index, age_us;
    uint64_t sink_us, transport_us;
};

static struct observation observe(pa_stream *s,const pa_timing_info *t)
{
    struct observation o={.object=(uintptr_t)s,.index=UINT32_MAX,.age_us=-1};
    struct timespec mono;
    struct timeval now;
    if (!clock_gettime(CLOCK_MONOTONIC,&mono))
        o.monotonic_us=(uint64_t)mono.tv_sec*1000000+mono.tv_nsec/1000;
    o.state=(int)pa_stream_get_state(s);
    if (o.state!=PA_STREAM_READY) return o;
    o.index=pa_stream_get_index(s);
    /* Only use data from an existing intercepted getter. Calling the
     * getter here would change the context error on PA_ERR_NODATA. */
    if (!t) return o;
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

/* A pre-created private health witness is invalidated on any failed
 * append. Do not alter the intercepted Pulse operation's return value.
 * A sticky process flag also prevents any later partial trace from
 * pretending to have reached a normal terminal disconnect. */
static void mark_receipt_failed(void)
{
    const char *health=getenv("CASKPORT_PA_TRACE_HEALTH");
    atomic_store_explicit(&receipt_failed,1,memory_order_relaxed);
    if (health && *health && unlink(health)<0)
    {
        /* A failed metadata unlink can still permit truncation; either
         * missing or empty health witness is rejected by the parser. */
        int fd=open(health,O_WRONLY|O_TRUNC|O_CLOEXEC|O_NOFOLLOW);
        if (fd>=0) close(fd);
    }
}

static void receipt(const char *event,int64_t arg,int result,struct observation o)
{
    const char *path=getenv("CASKPORT_PA_TRACE");
    char line[384];
    unsigned n;
    int fd,len,closed;
    int saved_errno=errno;
    ssize_t written;
    if (!path || !*path) return;
    if (atomic_load_explicit(&receipt_failed,memory_order_relaxed))
    {
        mark_receipt_failed();
        errno=saved_errno;
        return;
    }
    n=atomic_fetch_add_explicit(&rows,1,memory_order_relaxed);
    if (n>MAX_ROWS) { mark_receipt_failed(); errno=saved_errno; return; }
    if (n==MAX_ROWS) len=snprintf(line,sizeof line,"OVERFLOW %ld\n",(long)getpid());
    else len=snprintf(line,sizeof line,"%ld %" PRIxPTR " %" PRIu32 " %d %" PRIu64 " %s %" PRId64 " %d %d %d %" PRId64
                      " %" PRId64 " %" PRIu64 " %" PRIu64 " %" PRId64 "\n",
                      (long)getpid(),o.object,o.index,o.state,o.monotonic_us,event,arg,result,o.valid,o.playing,
                      o.read_index,o.write_index,o.sink_us,o.transport_us,o.age_us);
    if (len<=0 || len>=(int)sizeof line) { mark_receipt_failed(); errno=saved_errno; return; }
    fd=open(path,O_WRONLY|O_APPEND|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0) { mark_receipt_failed(); errno=saved_errno; return; }
    /* One append preserves row boundaries; a short write is a malformed
     * receipt and rejected by the independent parser. */
    written=write(fd,line,(size_t)len);
    closed=close(fd);
    if (written!=(ssize_t)len || closed!=0 || n==MAX_ROWS)
        mark_receipt_failed();
    errno=saved_errno;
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
    int saved=errno;
    struct observation o=observe(s,NULL);
    errno=saved;
    receipt("write",(int64_t)nbytes,result,o);
    return result;
}

pa_operation *pa_stream_cork(pa_stream *s,int yes,pa_stream_success_cb_t cb,void *data)
{
    __typeof__(&pa_stream_cork) fn=real_symbol("pa_stream_cork");
    int saved=errno;
    struct observation o=observe(s,NULL);
    errno=saved;
    pa_operation *result=fn(s,yes,cb,data);
    receipt("cork",yes,result?0:-1,o);
    return result;
}

pa_operation *pa_stream_flush(pa_stream *s,pa_stream_success_cb_t cb,void *data)
{
    __typeof__(&pa_stream_flush) fn=real_symbol("pa_stream_flush");
    int saved=errno;
    struct observation o=observe(s,NULL);
    errno=saved;
    pa_operation *result=fn(s,cb,data);
    receipt("flush",0,result?0:-1,o);
    return result;
}

pa_operation *pa_stream_drain(pa_stream *s,pa_stream_success_cb_t cb,void *data)
{
    __typeof__(&pa_stream_drain) fn=real_symbol("pa_stream_drain");
    int saved=errno;
    struct observation o=observe(s,NULL);
    errno=saved;
    pa_operation *result=fn(s,cb,data);
    receipt("drain",0,result?0:-1,o);
    return result;
}

int pa_stream_disconnect(pa_stream *s)
{
    __typeof__(&pa_stream_disconnect) fn=real_symbol("pa_stream_disconnect");
    int saved=errno;
    struct observation o=observe(s,NULL);
    errno=saved;
    int result=fn(s);
    receipt("disconnect",0,result,o);
    return result;
}

/* Record real getter results and requests made by Wine; no additional
 * PA timing query, callback wrapping or independently generated sample. */
const pa_timing_info *pa_stream_get_timing_info(pa_stream *s)
{
    __typeof__(&pa_stream_get_timing_info) fn=real_symbol("pa_stream_get_timing_info");
    const pa_timing_info *result=fn(s);
    int saved=errno;
    struct observation o=observe(s,result);
    errno=saved;
    receipt("timing",0,result?0:-1,o);
    return result;
}

int pa_stream_get_time(pa_stream *s,pa_usec_t *usec)
{
    __typeof__(&pa_stream_get_time) fn=real_symbol("pa_stream_get_time");
    int result=fn(s,usec);
    int saved=errno;
    struct observation o=observe(s,NULL);
    errno=saved;
    receipt("time",!result && usec?(int64_t)*usec:0,result,o);
    return result;
}

pa_operation *pa_stream_update_timing_info(pa_stream *s,pa_stream_success_cb_t cb,void *data)
{
    __typeof__(&pa_stream_update_timing_info) fn=real_symbol("pa_stream_update_timing_info");
    pa_operation *result=fn(s,cb,data);
    int saved=errno;
    struct observation o=observe(s,NULL);
    errno=saved;
    receipt("update",0,result?0:-1,o);
    return result;
}

void pa_stream_unref(pa_stream *s)
{
    __typeof__(&pa_stream_unref) fn=real_symbol("pa_stream_unref");
    int saved=errno;
    struct observation o=observe(s,NULL);
    errno=saved;
    fn(s);
    /* The object may be freed now. Only use its pre-operation snapshot.
     * An unref call is not proof that it was the final reference. */
    receipt("unref",0,0,o);
}
