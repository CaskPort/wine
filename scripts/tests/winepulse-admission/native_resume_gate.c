/* Native suspension/disconnect distinction, exact previous direct control plus bounded arms. */
#define _POSIX_C_SOURCE 200809L
#include <pulse/stream.h>
#include <pulse/mainloop.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define MAX_BYTES (4u*1024u*1024u)
static unsigned char pcm[MAX_BYTES];
static int command(const char *expected)
{
    char line[32];
    return fgets(line,sizeof line,stdin) && !strcmp(line,expected);
}
static void complete(pa_stream *s,int success,void *data){(void)s;*(int *)data=success?1:-1;}
static int iterate(pa_mainloop *m){return pa_mainloop_iterate(m,1,NULL)>=0;}
static int wait_op(pa_mainloop *m,pa_operation *op,int *done)
{
    if (!op) return 0;
    while (!*done && pa_operation_get_state(op)==PA_OPERATION_RUNNING)
        if (!iterate(m)){pa_operation_unref(op);return 0;}
    pa_operation_unref(op);
    return *done==1;
}
int main(int argc,char **argv)
{
    pa_mainloop *m=NULL;pa_context *c=NULL;pa_stream *s=NULL;
    pa_sample_spec spec={PA_SAMPLE_S16LE,48000,2};
    pa_channel_map map;
    pa_buffer_attr attr={.maxlength=(uint32_t)-1,.tlength=9600,.prebuf=4,.minreq=1920,.fragsize=(uint32_t)-1};
    pa_stream_flags_t flags=PA_STREAM_START_CORKED|PA_STREAM_START_UNMUTED|PA_STREAM_ADJUST_LATENCY|
                            PA_STREAM_DONT_MOVE|PA_STREAM_VARIABLE_RATE;
    FILE *f; size_t bytes,off=0;int done=0,rc=1,force,blocked=0,hold,prewarm;
    if(argc!=2 || (strcmp(argv[1],"force")&&strcmp(argv[1],"reference")&&
       strcmp(argv[1],"force-hold")&&strcmp(argv[1],"force-prewarm")))return 2;
    force=strcmp(argv[1],"reference")!=0;
    hold=!strcmp(argv[1],"force-hold");
    prewarm=!strcmp(argv[1],"force-prewarm");
    attr.tlength=spec.rate*4/20;attr.minreq=spec.rate*4/100;
    if(!(f=fopen("stimulus.pcm","rb")))return 2;
    bytes=fread(pcm,1,sizeof pcm,f);
    if(!bytes || bytes%4 || ferror(f) || fgetc(f)!=EOF || fclose(f))return 2;
    if(!(m=pa_mainloop_new()) || !(c=pa_context_new(pa_mainloop_get_api(m),"native-admission-control")))goto end;
    if(pa_context_connect(c,NULL,PA_CONTEXT_NOAUTOSPAWN,NULL)<0)goto end;
    while(pa_context_get_state(c)!=PA_CONTEXT_READY)
        if(!PA_CONTEXT_IS_GOOD(pa_context_get_state(c))||!iterate(m))goto end;
    if(!pa_channel_map_init_stereo(&map)||!(s=pa_stream_new(c,"admission-control",&spec,&map))||
       pa_stream_connect_playback(s,"gate",&attr,flags,NULL,NULL)<0)goto end;
    while(pa_stream_get_state(s)!=PA_STREAM_READY)
        if(!PA_STREAM_IS_GOOD(pa_stream_get_state(s))||!iterate(m))goto end;
    printf("READY NATIVE rate=%u frames=%zu\n",spec.rate,bytes/4);fflush(stdout);
    if(!command("GO\n"))goto end;
    /* Match prior native fixture: one initial aligned write while
     * corked, before starting the real stream. */
    while(!off)
    {
        size_t writable=pa_stream_writable_size(s);
        if(writable==(size_t)-1||!PA_STREAM_IS_GOOD(pa_stream_get_state(s)))goto end;
        writable=writable/4*4;
        if(writable)
        {
            size_t n=bytes<writable?bytes:writable;
            if(pa_stream_write(s,pcm,n,NULL,0,PA_SEEK_RELATIVE)<0)goto end;
            off=n;
        }
        else if(!iterate(m))goto end;
    }
    if(!wait_op(m,pa_stream_cork(s,0,complete,&done),&done))goto end;
    while(off<bytes)
    {
        size_t writable=pa_stream_writable_size(s);
        if(writable==(size_t)-1||!PA_STREAM_IS_GOOD(pa_stream_get_state(s)))goto end;
        writable=writable/4*4;
        if(writable)
        {
            size_t n=bytes-off<writable?bytes-off:writable;
            if(pa_stream_write(s,pcm+off,n,NULL,0,PA_SEEK_RELATIVE)<0)goto end;
            off+=n;
        }
        else if(force&&!blocked)
        {
            blocked=1;
            printf("BLOCKED writable=0 submitted=%zu remaining=%zu\n",off,bytes-off);fflush(stdout);
            if(prewarm)
            {
                done=0;if(!wait_op(m,pa_stream_cork(s,1,complete,&done),&done))goto end;
                puts("CORKED NATIVE");fflush(stdout);
            }
            if(!command("RESUME\n"))goto end;
            if(prewarm)
            {
                done=0;if(!wait_op(m,pa_stream_cork(s,0,complete,&done),&done))goto end;
                puts("UNCORKED NATIVE");fflush(stdout);
            }
        }
        else if(!iterate(m))goto end;
    }
    if(force&&!blocked)goto end;
    done=0;if(!wait_op(m,pa_stream_drain(s,complete,&done),&done))goto end;
    printf("DRAINED NATIVE submitted=%zu frames=%zu blocked=%d\n",off,bytes/4,blocked);fflush(stdout);
    if(hold&&!command("DISCONNECT\n"))goto end;
    if(pa_stream_disconnect(s)<0)goto end;
    pa_stream_unref(s);s=NULL;
    puts("DISCONNECTED NATIVE");fflush(stdout);rc=0;
end:
    if(s){pa_stream_disconnect(s);pa_stream_unref(s);}
    if(c){pa_context_disconnect(c);pa_context_unref(c);}
    if(m)pa_mainloop_free(m);
    return rc;
}
