#include <errno.h>
#include <fcntl.h>
#include <glob.h>
#include <linux/hidraw.h>
#include <linux/uhid.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include "fixture.h"

static long long now_ms(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC,&ts)<0) return -1;
    return ts.tv_sec*1000LL+ts.tv_nsec/1000000;
}
static int send_event(int fd, const struct uhid_event *event)
{
    ssize_t n=write(fd,event,sizeof(*event));
    if (n!=(ssize_t)sizeof(*event)) { perror("write UHID event"); return 1; }
    return 0;
}
static int wait_read(int fd, void *data, size_t size, long long deadline)
{
    struct pollfd pollfd={.fd=fd,.events=POLLIN};
    for (;;)
    {
        long long remaining=deadline-now_ms();
        if (remaining<=0) { fprintf(stderr,"deadline expired\n"); return -1; }
        int rc=poll(&pollfd,1,(int)remaining);
        if (rc<0 && errno==EINTR) continue;
        if (rc<=0 || !(pollfd.revents&POLLIN)) { fprintf(stderr,"poll rc=%d revents=%x\n",rc,pollfd.revents); return -1; }
        ssize_t n=read(fd,data,size);
        if (n<0 && (errno==EAGAIN || errno==EINTR)) continue;
        if (n<0) perror("read");
        return (int)n;
    }
}
static int wait_event(int fd, int type, struct uhid_event *event, long long deadline)
{
    for (;;)
    {
        struct uhid_event response={0};
        memset(event,0,sizeof(*event));
        if (wait_read(fd,event,sizeof(*event),deadline)<(int)sizeof(event->type)) return 1;
        printf("UHID_EVENT %u\n", event->type);
        if (event->type==(unsigned)type) return 0;
        if (event->type==UHID_GET_REPORT)
        {
            response.type=UHID_GET_REPORT_REPLY;
            response.u.get_report_reply.id=event->u.get_report.id;
            response.u.get_report_reply.err=EIO;
            if (send_event(fd,&response)) return 1;
        }
        else if (event->type==UHID_SET_REPORT)
        {
            response.type=UHID_SET_REPORT_REPLY;
            response.u.set_report_reply.id=event->u.set_report.id;
            response.u.set_report_reply.err=EIO;
            if (send_event(fd,&response)) return 1;
        }
        else if (event->type!=UHID_OPEN && event->type!=UHID_CLOSE) return 1;
    }
}
static int raw_count(void)
{
    glob_t g={0};
    int rc=glob("/dev/hidraw*",0,NULL,&g);
    int n=rc==GLOB_NOMATCH?0:rc==0?(int)g.gl_pathc:-1;
    globfree(&g);
    return n;
}
static int find_raw(const char *serial)
{
    glob_t g={0};
    struct hidraw_devinfo info={0};
    struct hidraw_report_descriptor desc={0};
    char uniq[128]={0};
    struct stat st;
    int fd=-1, size;
    long long deadline=now_ms()+5000;
    while (raw_count()==0 && now_ms()<deadline) usleep(50000);
    if (raw_count()!=1 || glob("/dev/hidraw*",0,NULL,&g)!=0 || g.gl_pathc!=1) goto done;
    fd=open(g.gl_pathv[0],O_RDWR|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0) { perror("open hidraw"); goto done; }
    if (fstat(fd,&st)<0 || !S_ISCHR(st.st_mode) ||
        ioctl(fd,HIDIOCGRAWINFO,&info)<0 ||
        (unsigned short)info.vendor!=FIXTURE_VID || (unsigned short)info.product!=FIXTURE_PID ||
        info.bustype!=BUS_USB || ioctl(fd,HIDIOCGRAWUNIQ(sizeof(uniq)),uniq)<0 ||
        strcmp(uniq,serial) || ioctl(fd,HIDIOCGRDESCSIZE,&size)<0 ||
        size!=(int)sizeof(descriptor))
        goto fail;
    desc.size=(unsigned)size;
    if (ioctl(fd,HIDIOCGRDESC,&desc)<0 || desc.size!=sizeof(descriptor) ||
        memcmp(desc.value,descriptor,sizeof(descriptor))) goto fail;
    /* Only this exact, kernel-confirmed fixture node in offline guest. */
    if (fchown(fd,65534,65534)<0 || fchmod(fd,0600)<0) goto fail;
    printf("HIDRAW_DESCRIPTOR_PASS bytes=%d serial=%s\n",size,serial);
    goto done;
fail:
    fprintf(stderr,"hidraw identity, descriptor or permission mismatch\n");
    close(fd); fd=-1;
done:
    globfree(&g);
    return fd;
}
int main(int argc,char **argv)
{
    struct uhid_event event={0};
    int fd=-1, raw=-1, created=0, rc=1, native, wrong;
    unsigned char readback[FIXTURE_LENGTH]={0};
    if (argc!=3 || geteuid()!=0 || !getenv("CASK_UHID_GUEST") ||
        strcmp(getenv("CASK_UHID_GUEST"),"1") ||
        (strcmp(argv[1],"native")&&strcmp(argv[1],"positive")&&strcmp(argv[1],"negative")) ||
        strncmp(argv[2],"CaskUHID-",9) || strlen(argv[2])>=sizeof(event.u.create2.uniq))
        return 2;
    setvbuf(stdout,NULL,_IONBF,0);
    native=!strcmp(argv[1],"native");
    wrong=!strcmp(argv[1],"negative");
    /* No pre-existing hidraw device, and no passthrough permitted in guest. */
    if (raw_count()!=0) { fprintf(stderr,"Unexpected preexisting hidraw device\n"); return 3; }
    fd=open("/dev/uhid",O_RDWR|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0) { perror("open /dev/uhid"); return 77; }
    event.type=UHID_CREATE2;
    snprintf((char*)event.u.create2.name,sizeof(event.u.create2.name),"CaskPort generic diagnostic fixture");
    snprintf((char*)event.u.create2.phys,sizeof(event.u.create2.phys),"caskport/input0");
    snprintf((char*)event.u.create2.uniq,sizeof(event.u.create2.uniq),"%s",argv[2]);
    event.u.create2.rd_size=sizeof(descriptor);
    memcpy(event.u.create2.rd_data,descriptor,sizeof(descriptor));
    event.u.create2.bus=BUS_USB;
    event.u.create2.vendor=FIXTURE_VID;
    event.u.create2.product=FIXTURE_PID;
    event.u.create2.version=1;
    if (send_event(fd,&event)) goto done;
    created=1;
    if (wait_event(fd,UHID_START,&event,now_ms()+5000) ||
        !(event.u.start.dev_flags&UHID_DEV_NUMBERED_INPUT_REPORTS) ||
        !(event.u.start.dev_flags&UHID_DEV_NUMBERED_OUTPUT_REPORTS)) goto done;
    raw=find_raw(argv[2]);
    if (raw<0) goto done;
    if (!native) { close(raw); raw=-1; }
    printf("READY %s\n",argv[2]);
    if (native && write(raw,output_report,sizeof(output_report))!=(ssize_t)sizeof(output_report)) goto done;
    if (wait_event(fd,UHID_OUTPUT,&event,now_ms()+(native?5000:310000)) ||
        event.u.output.rtype!=UHID_OUTPUT_REPORT ||
        event.u.output.size!=sizeof(output_report) ||
        memcmp(event.u.output.data,output_report,sizeof(output_report))) goto done;
    puts("FIXTURE_OUTPUT_MATCH");
    memset(&event,0,sizeof(event));
    event.type=UHID_INPUT2;
    event.u.input2.size=sizeof(input_report);
    memcpy(event.u.input2.data,input_report,sizeof(input_report));
    event.u.input2.data[2]+=(unsigned char)wrong;
    if (send_event(fd,&event)) goto done;
    printf("FIXTURE_INPUT_SENT %02x%02x%02x\n",event.u.input2.data[0],
           event.u.input2.data[1],event.u.input2.data[2]);
    if (native)
    {
        if (wait_read(raw,readback,sizeof(readback),now_ms()+5000)!=sizeof(readback) ||
            memcmp(readback,input_report,sizeof(readback))) goto done;
        puts("NATIVE_HIDRAW_ROUNDTRIP_PASS");
    }
    else while (getchar()!=EOF) {} /* supervisor closes input after PE exits */
    rc=0;
done:
    if (raw>=0) close(raw);
    if (created)
    {
        memset(&event,0,sizeof(event));
        event.type=UHID_DESTROY;
        if (send_event(fd,&event) || wait_event(fd,UHID_STOP,&event,now_ms()+5000)) rc=8;
        else puts("UHID_DESTROY_PASS");
    }
    close(fd);
    {
        long long deadline=now_ms()+5000;
        while (raw_count()>0 && now_ms()<deadline) usleep(50000);
        if (raw_count()!=0) rc=9;
    }
    return rc;
}
