/* Prototype Unix-side receiver. Call once before graphics locks. Linux little endian. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stddef.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <sys/stat.h>
#include <sys/time.h>
struct frame {void *base; size_t length; pid_t owner;};
struct header {char magic[4];uint32_t w,h,stride;};
static void discard_frame(struct frame *f)
{
    if (f->base) munmap(f->base,f->length);
    *f=(struct frame){0};
}
static int receive_frame(struct frame *f)
{
    const char *hint=getenv("CP_FRAME_ONCE");
    char expected[32], byte;
    int fd=-1, s=-1, ok=0;
    struct sockaddr_un addr={.sun_family=AF_UNIX};
    struct timeval tv={.tv_usec=250000};
    struct ucred peer;
    socklen_t n=sizeof(peer);
    struct stat st;
    struct header h;
    struct iovec iov={&byte,1};
    union {struct cmsghdr align;char buf[CMSG_SPACE(sizeof(int))];} ctl;
    struct msghdr msg={.msg_iov=&iov,.msg_iovlen=1,.msg_control=ctl.buf,.msg_controllen=sizeof(ctl.buf)};
    snprintf(expected,sizeof(expected),"%d",getppid());
    if (!hint || strcmp(hint,expected) || f->base) return 0;
    int len=snprintf(addr.sun_path+1,sizeof(addr.sun_path)-1,"cp-client-%s",expected);
    s=socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0);
    if (s<0) return 0;
    if (setsockopt(s,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof(tv)) ||
        setsockopt(s,SOL_SOCKET,SO_SNDTIMEO,&tv,sizeof(tv)) ||
        connect(s,(struct sockaddr*)&addr,offsetof(struct sockaddr_un,sun_path)+1+len) ||
        getsockopt(s,SOL_SOCKET,SO_PEERCRED,&peer,&n) || peer.uid!=getuid() || peer.pid!=getppid()) goto end;
    if (recvmsg(s,&msg,MSG_CMSG_CLOEXEC)!=1) goto end;
    struct cmsghdr *c=CMSG_FIRSTHDR(&msg);
    if (!c || c->cmsg_level!=SOL_SOCKET || c->cmsg_type!=SCM_RIGHTS) goto end;
    if (c->cmsg_len!=CMSG_LEN(sizeof(int))) {
        for(size_t i=0;i<(c->cmsg_len-CMSG_LEN(0))/sizeof(int);i++) close(((int*)CMSG_DATA(c))[i]);
        goto end;
    }
    memcpy(&fd,CMSG_DATA(c),sizeof(fd));
    if (byte!='F' || (msg.msg_flags&MSG_CTRUNC) || fstat(fd,&st) || !S_ISREG(st.st_mode) ||
        fcntl(fd,F_GET_SEALS)!=15 || pread(fd,&h,sizeof(h),0)!=sizeof(h) ||
        memcmp(h.magic,"CPF1",4) || !h.w || !h.h || h.w>8192 || h.h>8192 ||
        h.w*h.h>16777216 || h.stride!=4*h.w || (uint64_t)st.st_size!=16+h.stride*h.h) goto end;
    void *p=mmap(NULL,st.st_size,PROT_READ,MAP_PRIVATE,fd,0);
    if (p==MAP_FAILED) goto end;
    if (madvise(p,st.st_size,MADV_DONTFORK) || madvise(p,st.st_size,MADV_DONTDUMP)) {
        munmap(p,st.st_size);
        goto end;
    }
    *f=(struct frame){p,st.st_size,getpid()};
    ok=1;
end:
    if (fd>=0) close(fd);
    close(s);
    return ok;
}
/* Serialized by caller. Caller validates desktop source, identity transforms,
 * full unclipped SRCCOPY and 32-bit BI_RGB DIB section before invoking. */
static int consume_frame(struct frame *f,void *dst,size_t bytes,unsigned w,unsigned height,int bottom_up)
{
    const struct header *h=f->base;
    if (!h || getpid()!=f->owner || !dst || h->w!=w || h->h!=height || bytes!=f->length-16) return 0;
    for(unsigned y=0;y<height;y++)
        memcpy((char*)dst+(bottom_up?height-1-y:y)*h->stride,(const char*)(h+1)+y*h->stride,h->stride);
    discard_frame(f);
    return 1;
}
