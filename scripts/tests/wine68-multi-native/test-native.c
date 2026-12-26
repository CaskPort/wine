#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <inttypes.h>
#include <string.h>
#include <libavformat/avformat.h>
#include <libavutil/mem.h>
#include <libavutil/mathematics.h>
#include <stddef.h>
typedef uint64_t UINT64;
typedef int64_t INT64,LONGLONG;
typedef uint32_t UINT32,ULONG;
typedef int32_t INT32,NTSTATUS,HRESULT,BOOL;
#define FALSE 0
#include "byte-guard.inc"
typedef uintptr_t UINT_PTR;
typedef unsigned char BYTE;
#define STATUS_SUCCESS 0
#define STATUS_UNSUCCESSFUL (-1)
#define FAILED(x) ((x)<0)
#define CDECL
#define TRACE(...) ((void)0)
#define WARN(...) ((void)0)
#define min(a,b) ((a)<(b)?(a):(b))
#define CONTAINING_RECORD(ptr,type,field) ((type*)((char*)(ptr)-offsetof(type,field)))
struct context { unsigned char *data; int64_t position,length; unsigned cache,reads,denied,seeks; int flushing; };
struct winedmo_stream { int dummy; };
struct dmo_parser {
    struct {struct winedmo_stream stream;LONGLONG position,file_size;} winedmo_stream;
    int read_flushing;
    struct context *reader;
};
struct stream_context {UINT64 stream,length,position;UINT32 capacity,size;BYTE buffer[];};
struct dispatch_callback_params {UINT64 callback;};
struct seek_callback_params {struct dispatch_callback_params dispatch;UINT64 context;INT64 offset;};
struct read_callback_params {struct dispatch_callback_params dispatch;UINT64 context;INT32 size;};
static struct dmo_parser parser;
static struct stream_context *current;
static unsigned sync_calls,non_eof_zero,eof_zero;
static HRESULT IAsyncReader_SyncRead(struct context *c,LONGLONG pos,ULONG n,BYTE *buffer)
{
    assert(pos>=0 && pos+n<=c->length);++sync_calls;memcpy(buffer,c->data+pos,n);return 0;
}
#include "pe-callback.inc"
static int KeUserDispatchCallback(void *arg,ULONG n,void **out,ULONG *ret_len)
{
    struct dispatch_callback_params *dispatch=arg;static UINT64 ret_pos;static ULONG ret_size;
    struct context *c=parser.reader;
    if(dispatch->callback==1){
        struct seek_callback_params *p=arg;assert(n==sizeof(*p)&&p->context==(UINT_PTR)current);
        ret_pos=p->offset;int status=dmo_stream_seek_cb(&parser.winedmo_stream.stream,&ret_pos);
        *out=&ret_pos;*ret_len=sizeof(ret_pos);return status;
    }
    assert(dispatch->callback==2);
    struct read_callback_params *p=arg;assert(n==sizeof(*p)&&p->context==(UINT_PTR)current);
    ++c->reads;parser.read_flushing=c->flushing;
    ret_size=p->size;unsigned before=sync_calls;
    LONGLONG position=parser.winedmo_stream.position;
    int status=dmo_stream_read_cb(&parser.winedmo_stream.stream,current->buffer,&ret_size);
    if(!ret_size && position<parser.winedmo_stream.file_size){
        assert(parser.read_flushing && sync_calls==before && position==parser.winedmo_stream.position);
        ++non_eof_zero;++c->denied;
    }else if(!ret_size)++eof_zero;
    *out=&ret_size;*ret_len=sizeof(ret_size);return status;
}
#include "unix-callback.inc"
static int64_t seek_count(void *o,int64_t off,int whence)
{++parser.reader->seeks;return unix_seek_callback(o,off,whence);}
static AVFormatContext *open_format(struct context *c)
{
    c->position=0;c->cache=c->reads=c->denied=c->seeks=c->flushing=0;
    AVFormatContext *f=avformat_alloc_context();assert(f);
    parser=(struct dmo_parser){.winedmo_stream={.file_size=c->length},.reader=c};
    current=calloc(1,sizeof(*current)+0x40000);assert(current);current->length=c->length;current->capacity=0x40000;
    seek_callback=1;read_callback=2;sync_calls=non_eof_zero=eof_zero=0;
    f->pb=avio_alloc_context(NULL,0,0,current,unix_read_callback,NULL,seek_count);assert(f->pb);
    assert(avformat_open_input(&f,NULL,NULL,NULL)>=0);
    assert(avformat_find_stream_info(f,NULL)>=0);
    assert(f->nb_streams==2&&f->streams[0]->codecpar->codec_id==AV_CODEC_ID_MPEG2VIDEO&&f->streams[1]->codecpar->codec_id==AV_CODEC_ID_MP2);
    assert(f->streams[0]->time_base.num==1&&f->streams[0]->time_base.den==90000);
    return f;
}
static void close_format(AVFormatContext *f)
{AVIOContext *pb=f->pb;avformat_close_input(&f);av_freep(&pb->buffer);avio_context_free(&pb);free(current);current=NULL;}
static int scan(AVFormatContext *f,int n)
{AVPacket *p=av_packet_alloc();int i;for(i=0;i<n&&av_read_frame(f,p)>=0;i++)av_packet_unref(p);av_packet_free(&p);return i;}
static int describe(AVFormatContext *f,int64_t key_pts,int64_t key_dts,int64_t key_pos,int target_id,int method)
{
    AVPacket *p=av_packet_alloc();int seen[2]={0},exact=0,found_audio=0,i;
    for(i=0;i<64&&(!seen[0]||!seen[1])&&av_read_frame(f,p)>=0;i++){
        if(!seen[p->stream_index]++){
            printf(" %s pts=%"PRId64" dts=%"PRId64" pos=%"PRId64" size=%d key=%d",
                p->stream_index?"audio":"video",p->pts,p->dts,p->pos,p->size,!!(p->flags&AV_PKT_FLAG_KEY));
            if(p->stream_index==0){
                exact=p->pts==key_pts&&p->dts==key_dts&&p->pos==key_pos&&(p->flags&AV_PKT_FLAG_KEY);
                if(method<3)assert(p->pts==(target_id==40?158400:302400)&&p->dts==key_pts&&
                    p->pos==(target_id==40?39856:78772)&&p->size==146&&!(p->flags&AV_PKT_FLAG_KEY));
                else assert(p->size==455);
            }else{
                found_audio=p->pts!=AV_NOPTS_VALUE&&p->dts!=AV_NOPTS_VALUE&&p->size>0;
                assert(p->pts==p->dts);
                if(method<3)assert(p->pts==(target_id==40?146031:289443)&&p->pos==(target_id==40?40044:78960));
                else assert(p->pts==(target_id==40?143680:287092)&&p->pos==(target_id==40?39480:78396));
            }
        }
        av_packet_unref(p);
    }
    av_packet_free(&p);printf(" exact=%d audio=%d\n",exact,found_audio);assert(found_audio);return exact;
}
struct target {int64_t pts,dts,pos;};
static const struct target targets[]={{147600,144000,38916},{291600,288000,77832}};
enum method{GENERIC,VIDEO_FILE,VIDEO_FRAME,VIDEO_DTS_REFERENCE,BYTE_REFERENCE};
static int seek(AVFormatContext *f,enum method m,const struct target *t)
{
    switch(m){
    case GENERIC:{int64_t u=av_rescale_q(t->pts,(AVRational){1,90000},AV_TIME_BASE_Q);return avformat_seek_file(f,-1,INT64_MIN,u,u,AVSEEK_FLAG_BACKWARD);}
    case VIDEO_FILE:return avformat_seek_file(f,0,INT64_MIN,t->pts,t->pts,AVSEEK_FLAG_BACKWARD);
    case VIDEO_FRAME:return av_seek_frame(f,0,t->pts,AVSEEK_FLAG_BACKWARD);
    case VIDEO_DTS_REFERENCE:return av_seek_frame(f,0,t->dts,AVSEEK_FLAG_BACKWARD);
    case BYTE_REFERENCE:return av_seek_frame(f,-1,t->pos,AVSEEK_FLAG_BYTE);
    }
    abort();
}
int main(int argc,char **argv){
    assert(argc==2&&avformat_version()==AV_VERSION_INT(60,16,100));struct context c={0};FILE *f=fopen(argv[1],"rb");assert(f);
    assert(!fseek(f,0,SEEK_END));c.length=ftell(f);rewind(f);c.data=malloc(c.length);assert(c.data&&fread(c.data,1,c.length,f)==(size_t)c.length);fclose(f);
    printf("libavformat %u length=%"PRId64"\n",avformat_version(),c.length);
    int scans[]={3,100,260,550},failure=0;
    for(int k=0;k<4;k++)for(int j=0;j<2;j++)for(int m=0;m<=BYTE_REFERENCE;m++)for(int blocked=0;blocked<=1;blocked++){
        AVFormatContext *a=open_format(&c);assert(scan(a,scans[k])==scans[k]);
        c.flushing=blocked;unsigned rr=c.reads,ss=c.seeks,dd=c.denied;int64_t before=avio_tell(a->pb);
        int guard=mpeg2_eof_byte_seek_read_free(a->pb,targets[j].pos);
        int ret=seek(a,m,&targets[j]);printf("scan=%d target=%d method=%d blocked=%d before=%"PRId64" byte_guard=%d ret=%d reads=%u denied=%u seeks=%u",scans[k],j?80:40,m,blocked,before,guard,ret,c.reads-rr,c.denied-dd,c.seeks-ss);
        c.flushing=0;
        if(ret>=0){
            int exact=describe(a,targets[j].pts,targets[j].dts,targets[j].pos,j?80:40,m);
            assert(exact==(m>=VIDEO_DTS_REFERENCE));
            assert(!blocked || (m==BYTE_REFERENCE && c.denied==dd));
        }else{assert(ret==-1 && blocked && m<BYTE_REFERENCE);printf(" nonEOF_zero=%u EOF_zero=%u\n",non_eof_zero,eof_zero);if(m==GENERIC&&blocked&&c.denied>dd){assert(non_eof_zero>0);failure++;}}
        close_format(a);
    }
    assert(failure==8);printf("GENERIC_FAILURE_REPRODUCED=%d\n",failure);
    parser=(struct dmo_parser){.winedmo_stream={.file_size=c.length,.position=38916},.reader=&c}; BYTE buf[4];ULONG n=4;
    sync_calls=0;parser.read_flushing=1;
    assert(!dmo_stream_read_cb(&parser.winedmo_stream.stream,buf,&n)&&n==0&&sync_calls==0&&parser.winedmo_stream.position==38916);
    n=4;parser.read_flushing=0;
    assert(!dmo_stream_read_cb(&parser.winedmo_stream.stream,buf,&n)&&n==4&&sync_calls==1&&parser.winedmo_stream.position==38920);
    assert(!memcmp(buf,c.data+38916,4));
    n=4;parser.winedmo_stream.position=c.length;
    assert(!dmo_stream_read_cb(&parser.winedmo_stream.stream,buf,&n)&&n==0&&sync_calls==1&&parser.winedmo_stream.position==c.length);
    puts("Exact PE callback: flushing non-EOF zero vs valid-offset read vs natural EOF PASS");
    free(c.data);
}
