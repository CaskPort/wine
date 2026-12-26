/* Compiled against FFmpeg 6.1.x and source-extracted Wine index decisions. */
#include <assert.h>
#include <stdint.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <libavformat/avformat.h>
#include <libavutil/mathematics.h>
#include <libavutil/mem.h>
typedef int BOOL;
typedef uint64_t UINT64;
typedef uint32_t UINT32;
typedef int NTSTATUS;
#define TRUE 1
#define FALSE 0
#define STATUS_END_OF_FILE 1
#define STATUS_SUCCESS 0
#define STATUS_NOT_SUPPORTED 2
#define STATUS_UNSUCCESSFUL 3
#define WINEDMO_DEMUXER_SEEK_EOF_IDLE 1
#define WINEDMO_DEMUXER_SEEK_READ_IDLE 2
#define TRACE(...) do { if (0) fprintf(stderr,__VA_ARGS__); } while(0)
#define WARN TRACE
#define ERR TRACE
#define wine_dbgstr_longlong(x) "timestamp"
#define debugstr_averr(x) "error"
struct stream_context {
    unsigned char *bytes;
    uint64_t position,length;
    unsigned int read_calls,seek_calls,blocked_reads,cache_size;
    int flushing, fail_seek;
};
struct mpeg2_eof_index;
struct stream {
    void *filter;
    BOOL eos,timestamp_base_set;
    int64_t timestamp_base,last_pts,next_pts,final_last_pts,final_next_pts;
    unsigned final_repeated_pts;
};
struct demuxer {
    AVFormatContext *ctx;
    struct stream_context *stream_context;
    int64_t timestamp_base;
    BOOL direct_url,nonseekable;
    struct mpeg2_eof_index *eof_index;
    struct stream *streams,*last_stream;
    AVPacket *last_packet;
};
struct demuxer_seek_params {struct demuxer *demuxer;int64_t timestamp;UINT32 flags;};
static struct demuxer *get_demuxer(struct demuxer *d){return d;}
static unsigned int fallback_calls,reset_calls;
static NTSTATUS raw_mpegvideo_seek(struct demuxer *d,int64_t t)
{(void)d;(void)t;++fallback_calls;return STATUS_NOT_SUPPORTED;}
static void av_bsf_flush(void *filter){(void)filter;++reset_calls;}
/* Model the original finite IAsyncReader callbacks, including no read
 * while flushing. AVFormat/AVIO calls themselves are actual libavformat. */
static int unix_read_callback(void *opaque, uint8_t *buf, int size)
{
    struct stream_context *s=opaque;
    int total=0;
    const unsigned capacity=0x40000; /* winedmo stream_context_create */
    ++s->read_calls;
    if(s->position>=s->length) return AVERROR_EOF;
    if((uint64_t)size>s->length-s->position) size=s->length-s->position;
    while(size) {
        unsigned offset=s->position%capacity;
        unsigned step;
        if(!s->cache_size){
            if(s->flushing){++s->blocked_reads;break;}
            uint64_t remaining=s->length-(s->position-offset);
            s->cache_size=remaining<capacity?remaining:capacity;
        }
        if(offset>=s->cache_size)break;
        step=s->cache_size-offset;
        if(step>(unsigned)size)step=size;
        memcpy(buf,s->bytes+s->position,step);buf+=step;
        s->position+=step;size-=step;total+=step;
        if(!(s->position%capacity))s->cache_size=0;
    }
    return total?total:AVERROR_EOF;
}
static int64_t unix_seek_callback(void *opaque,int64_t off,int whence)
{
    struct stream_context *s=opaque;
    ++s->seek_calls;
    if(whence==AVSEEK_SIZE) return s->length;
    if(whence==SEEK_CUR) off+=s->position;
    if(s->fail_seek && whence==SEEK_SET && off==16356) return AVERROR(EIO);
    if(whence==SEEK_END) off+=s->length;
    if(off<0||(uint64_t)off>s->length) return AVERROR(EINVAL);
    if((uint64_t)off/0x40000!=s->position/0x40000)s->cache_size=0;
    s->position=off;return off;
}
#include "wine-index.inc"
#include "wine-seek.inc"
static void open_demux(struct demuxer *d,struct stream_context *s)
{
    memset(d,0,sizeof(*d));s->position=s->flushing=s->read_calls=s->blocked_reads=s->seek_calls=s->cache_size=s->fail_seek=0;
    fallback_calls=reset_calls=0;
    d->timestamp_base=AV_NOPTS_VALUE;d->stream_context=s;
    assert((d->ctx=avformat_alloc_context()));
    assert((d->ctx->pb=avio_alloc_context(NULL,0,0,s,unix_read_callback,NULL,unix_seek_callback)));
    assert(avformat_open_input(&d->ctx,NULL,NULL,NULL)>=0);
    assert(avformat_find_stream_info(d->ctx,NULL)>=0);
    mpeg2_eof_index_create(d);assert(d->eof_index);
    assert((d->streams=calloc(d->ctx->nb_streams,sizeof(*d->streams))));
}
static void close_demux(struct demuxer *d)
{
    AVIOContext *pb=d->ctx->pb;
    avformat_close_input(&d->ctx);
    av_freep(&pb->buffer);avio_context_free(&pb);free(d->eof_index);free(d->streams);
}
static void scan(struct demuxer *d,int n)
{
    AVPacket *p=av_packet_alloc();int i,ret=0;
    assert(p);
    for(i=0;i<n;i++){
        if((ret=av_read_frame(d->ctx,p))<0) break;
        mpeg2_eof_index_record(d,p);av_packet_unref(p);
    }
    if(ret==AVERROR_EOF)mpeg2_eof_index_finish(d,STATUS_END_OF_FILE);
    assert(d->eof_index->valid&&d->eof_index->count);
    av_packet_free(&p);
}
static void packet_id(struct demuxer *d,int64_t pts,int64_t dts,int64_t pos,int size,int key)
{
    AVPacket *p=av_packet_alloc();assert(p);
    assert(av_read_frame(d->ctx,p)>=0);
    printf("packet pts=%"PRId64" dts=%"PRId64" pos=%"PRId64" size=%d key=%d\n",p->pts,p->dts,p->pos,p->size,!!(p->flags&AV_PKT_FLAG_KEY));
    assert(p->pts==pts&&p->dts==dts&&p->pos==pos&&p->size==size&&!!(p->flags&AV_PKT_FLAG_KEY)==key);
    av_packet_free(&p);
}
static void native(struct stream_context *s)
{
    struct demuxer d;struct mpeg2_eof_key k;
    unsigned reads;int64_t before;
    open_demux(&d,s);scan(&d,260);
    assert(!d.eof_index->complete);
    /* Baseline generic fallback, exact observed target. */
    s->flushing=1;
    assert(demuxer_seek(&(struct demuxer_seek_params){&d,16400000,0})==STATUS_SUCCESS);
    assert(fallback_calls==1&&reset_calls==1);
    s->flushing=0;
    packet_id(&d,158400,147600,16920,146,0);
    close_demux(&d);

    open_demux(&d,s);scan(&d,260);
    assert(!d.eof_index->complete&&d.eof_index->last_dts>=147600);
    s->flushing=1;reads=s->read_calls;before=avio_tell(d.ctx->pb);
    assert(demuxer_seek(&(struct demuxer_seek_params){&d,16400000,WINEDMO_DEMUXER_SEEK_READ_IDLE})==STATUS_SUCCESS);
    assert(avio_tell(d.ctx->pb)==16356&&s->read_calls==reads&&fallback_calls==0&&reset_calls==1);
    printf("partial indexed seek %lld -> %lld, no callback reads\n",(long long)before,(long long)avio_tell(d.ctx->pb));
    s->flushing=0;packet_id(&d,147600,144000,16356,455,1);
    assert(!mpeg2_eof_index_take(&d,WINEDMO_DEMUXER_SEEK_READ_IDLE,16400000,&k));
    close_demux(&d);

    /* Fault at the exact byte seek: no generic reset/seek inside the
     * private operation. Restore with the ordinary seek explicitly. */
    open_demux(&d,s);scan(&d,260);s->flushing=1;s->fail_seek=1;reads=s->read_calls;
    assert(demuxer_seek(&(struct demuxer_seek_params){&d,16400000,WINEDMO_DEMUXER_SEEK_READ_IDLE})==STATUS_UNSUCCESSFUL);
    assert(s->read_calls==reads&&fallback_calls==0&&reset_calls==0);
    s->fail_seek=0;
    assert(demuxer_seek(&(struct demuxer_seek_params){&d,16400000,0})==STATUS_SUCCESS);
    assert(fallback_calls==1&&reset_calls==1);
    s->flushing=0;packet_id(&d,158400,147600,16920,146,0);close_demux(&d);

    /* Out-of-coverage rejected before any AVIO mutation, then first-pass
     * index consumed; generic fallback is still the caller's decision. */
    open_demux(&d,s);scan(&d,10);before=avio_tell(d.ctx->pb);reads=s->read_calls;
    assert(demuxer_seek(&(struct demuxer_seek_params){&d,16400000,WINEDMO_DEMUXER_SEEK_READ_IDLE})==STATUS_NOT_SUPPORTED);
    assert(avio_tell(d.ctx->pb)==before&&s->read_calls==reads&&fallback_calls==0&&reset_calls==0);
    close_demux(&d);
}
static void cases(struct stream_context *s)
{
    struct demuxer d;struct mpeg2_eof_key k;AVPacket p={0};int i;
    unsigned flags[]={0,WINEDMO_DEMUXER_SEEK_EOF_IDLE,WINEDMO_DEMUXER_SEEK_READ_IDLE|WINEDMO_DEMUXER_SEEK_EOF_IDLE};
    for(i=0;i<3;i++){
        open_demux(&d,s);scan(&d,260);
        assert(!mpeg2_eof_index_take(&d,flags[i],16400000,&k)&&d.eof_index->consumed);
        assert(!mpeg2_eof_index_take(&d,WINEDMO_DEMUXER_SEEK_READ_IDLE,16400000,&k));
        close_demux(&d);
    }
    open_demux(&d,s);scan(&d,10);
    assert(!mpeg2_eof_index_take(&d,WINEDMO_DEMUXER_SEEK_READ_IDLE,16400000,&k));
    close_demux(&d);
    open_demux(&d,s);scan(&d,1000);
    assert(d.eof_index->complete);
    assert(!mpeg2_eof_index_take(&d,WINEDMO_DEMUXER_SEEK_READ_IDLE,16400000,&k));close_demux(&d);
    open_demux(&d,s);scan(&d,1000);
    assert(mpeg2_eof_index_take(&d,WINEDMO_DEMUXER_SEEK_EOF_IDLE,16400000,&k)&&k.pos==16356);
    close_demux(&d);
    for(i=0;i<7;i++){
        open_demux(&d,s);scan(&d,260);
        p=(AVPacket){.stream_index=0,.pts=d.eof_index->last_dts+3600,.dts=d.eof_index->last_dts+3600,
                .duration=3600,.pos=d.eof_index->last_pos+188,.flags=0};
        switch(i){case 0:p.stream_index=1;break;case 1:p.dts+=3600;break;case 2:p.pos=d.eof_index->last_pos;break;
            case 3:p.flags=AV_PKT_FLAG_CORRUPT;break;case 4:p.duration=0;break;case 5:p.pts=AV_NOPTS_VALUE;break;
            case 6:p.dts=INT64_MAX;break;}
        mpeg2_eof_index_record(&d,&p);
        assert(!d.eof_index->valid&&!mpeg2_eof_index_take(&d,WINEDMO_DEMUXER_SEEK_READ_IDLE,16400000,&k));
        close_demux(&d);
    }
    open_demux(&d,s);scan(&d,260);mpeg2_eof_index_finish(&d,2);
    assert(!mpeg2_eof_index_take(&d,WINEDMO_DEMUXER_SEEK_READ_IDLE,16400000,&k));close_demux(&d);
    open_demux(&d,s);scan(&d,260);
    assert(!mpeg2_eof_byte_seek_read_free(d.ctx->pb,d.ctx->pb->pos+1));
    close_demux(&d);
    printf("index wrong-flags/coverage/EOF/repeated/malformed/read-free controls PASS\n");
}
int main(int argc,char **argv)
{
    struct stream_context s={0};FILE *f;long n;
    assert(argc==2);assert((f=fopen(argv[1],"rb")));
    assert(!fseek(f,0,SEEK_END));assert((n=ftell(f))>0);rewind(f);s.length=n;
    assert((s.bytes=malloc(n))&&fread(s.bytes,1,n,f)==(size_t)n);fclose(f);
    assert(LIBAVFORMAT_VERSION_INT == AV_VERSION_INT(60,16,100));
    assert(avformat_version() == LIBAVFORMAT_VERSION_INT);
    printf("libavformat %u.%u.%u\n",LIBAVFORMAT_VERSION_MAJOR,LIBAVFORMAT_VERSION_MINOR,LIBAVFORMAT_VERSION_MICRO);
    native(&s);cases(&s);free(s.bytes);return 0;
}
