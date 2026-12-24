#include <errno.h>
#include <ctype.h>
#include <fcntl.h>
#include <glob.h>
#include <linux/hidraw.h>
#include <linux/input.h>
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
/* Resolve by exact sysfs HID_ID and unique serial before opening any node.
 * No unrelated HID identities are logged or opened. */
static int match_raw(const char *serial, char *path, size_t cap)
{
    glob_t g={0};
    int rc=glob("/dev/hidraw*",0,NULL,&g), count=0;
    if (rc==GLOB_NOMATCH) return 0;
    if (rc) return -1;
    for (size_t i=0;i<g.gl_pathc;i++)
    {
        const char *base=strrchr(g.gl_pathv[i],'/')+1;
        char sys[256],line[256],expected[128];
        int identity=0,unique=0;
        if (strncmp(base,"hidraw",6) || !base[6]) continue;
        for (const char *q=base+6;*q;q++) if (!isdigit((unsigned char)*q)) { base=NULL; break; }
        if (!base) continue;
        if (snprintf(sys,sizeof(sys),"/sys/class/hidraw/%s/device/uevent",base)>=(int)sizeof(sys)) continue;
        FILE *f=fopen(sys,"r");
        if (!f) continue;
        snprintf(expected,sizeof(expected),"HID_UNIQ=%s\n",serial);
        while (fgets(line,sizeof(line),f))
        {
            if (!strcmp(line,"HID_ID=0003:0000F123:0000C402\n")) identity=1;
            if (!strcmp(line,expected)) unique=1;
        }
        fclose(f);
        if (identity && unique)
        {
            ++count;
            if (snprintf(path,cap,"%s",g.gl_pathv[i])>=(int)cap) count=-1;
        }
    }
    globfree(&g);
    return count;
}
static int find_raw(const char *serial, char *path, size_t cap)
{
    struct hidraw_devinfo info={0};
    struct hidraw_report_descriptor desc={0};
    char uniq[128]={0};
    struct stat st;
    int fd=-1, size, count;
    long long deadline=now_ms()+5000;
    do {
        count=match_raw(serial,path,cap);
        if (count!=0) break;
        usleep(50000);
    } while (now_ms()<deadline);
    if (count!=1) return -1;
    fd=open(path,O_RDWR|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0) { perror("open hidraw"); return -1; }
    if (fstat(fd,&st)<0 || !S_ISCHR(st.st_mode) ||
        ioctl(fd,HIDIOCGRAWINFO,&info)<0 ||
        (unsigned short)info.vendor!=FIXTURE_VID || (unsigned short)info.product!=FIXTURE_PID ||
        info.bustype!=BUS_USB || ioctl(fd,HIDIOCGRAWUNIQ(sizeof(uniq)),uniq)<0 ||
        strcmp(uniq,serial) || ioctl(fd,HIDIOCGRDESCSIZE,&size)<0 ||
        size!=(int)sizeof(descriptor)) goto fail;
    desc.size=(unsigned)size;
    if (ioctl(fd,HIDIOCGRDESC,&desc)<0 || desc.size!=sizeof(descriptor) ||
        memcmp(desc.value,descriptor,sizeof(descriptor))) goto fail;
    if (fchown(fd,65534,65534)<0 || fchmod(fd,0600)<0) goto fail;
    printf("HIDRAW_DESCRIPTOR_PASS bytes=%d serial=%s\n",size,serial);
    return fd;
fail:
    fprintf(stderr,"hidraw identity, descriptor or permission mismatch\n");
    close(fd);
    return -1;
}
static int has_bit(const unsigned char *bits,unsigned n)
{
    return !!(bits[n/8]&(1u<<(n%8)));
}
static int find_evdev(const char *serial,char *path,size_t cap)
{
    long long deadline=now_ms()+5000;
    do
    {
        glob_t g={0};
        int rc=glob("/dev/input/event*",0,NULL,&g),count=0;
        if (rc!=0&&rc!=GLOB_NOMATCH) return -1;
        for (size_t i=0;i<g.gl_pathc;i++)
        {
            const char *base=strrchr(g.gl_pathv[i],'/')+1;
            char sys[256],actual[128];
            if (snprintf(sys,sizeof(sys),"/sys/class/input/%s/device/uniq",base)>=(int)sizeof(sys)) continue;
            FILE *f=fopen(sys,"r");
            if (!f) continue;
            int found=fgets(actual,sizeof(actual),f)!=NULL;
            fclose(f);
            if (!found) continue;
            actual[strcspn(actual,"\r\n")]=0;
            if (strcmp(actual,serial)) continue;
            count++;
            if (snprintf(path,cap,"%s",g.gl_pathv[i])>=(int)cap) count=-1;
        }
        globfree(&g);
        if (count==1) break;
        if (count!=0 || now_ms()>=deadline) return -1;
        usleep(50000);
    } while (1);
    int fd=open(path,O_RDONLY|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
    struct stat st;
    struct input_id id={0};
    struct input_absinfo x,y;
    char uniq[128]={0};
    unsigned char abits[(ABS_MAX+8)/8]={0},kbits[(KEY_MAX+8)/8]={0};
    if (fd<0) return -1;
    if (fstat(fd,&st)<0||!S_ISCHR(st.st_mode)||ioctl(fd,EVIOCGID,&id)<0||
        id.bustype!=BUS_USB||id.vendor!=FIXTURE_VID||id.product!=FIXTURE_PID||
        ioctl(fd,EVIOCGUNIQ(sizeof(uniq)),uniq)<0||strcmp(uniq,serial)||
        ioctl(fd,EVIOCGBIT(EV_ABS,sizeof(abits)),abits)<0||
        ioctl(fd,EVIOCGBIT(EV_KEY,sizeof(kbits)),kbits)<0||
        !has_bit(abits,ABS_X)||!has_bit(abits,ABS_Y)||
        ioctl(fd,EVIOCGABS(ABS_X),&x)<0||ioctl(fd,EVIOCGABS(ABS_Y),&y)<0||
        x.minimum!=-127||x.maximum!=127||y.minimum!=-127||y.maximum!=127)
        goto fail;
    for (unsigned i=0;i<4;i++) if (!has_bit(kbits,BTN_GAMEPAD+i)) goto fail;
    if (fchown(fd,65534,65534)<0||fchmod(fd,0600)<0) goto fail;
    printf("EVDEV_CAPS_PASS serial=%s axes=-127:127 buttons=4\n",serial);
    return fd;
fail:
    fprintf(stderr,"evdev identity/capability mismatch\n");
    close(fd);return -1;
}
static int service(int fd)
{
    struct uhid_event event={0},response={0};
    ssize_t n=read(fd,&event,sizeof(event));
    if (n<0&&(errno==EAGAIN||errno==EINTR)) return 0;
    if (n<(ssize_t)sizeof(event.type)) return 1;
    printf("UHID_EVENT %u\n",event.type);
    if (event.type==UHID_GET_REPORT)
    {
        response.type=UHID_GET_REPORT_REPLY;
        response.u.get_report_reply.id=event.u.get_report.id;
        response.u.get_report_reply.err=EIO;
        return send_event(fd,&response);
    }
    if (event.type==UHID_SET_REPORT)
    {
        response.type=UHID_SET_REPORT_REPLY;
        response.u.set_report_reply.id=event.u.set_report.id;
        response.u.set_report_reply.err=EIO;
        return send_event(fd,&response);
    }
    return event.type!=UHID_OPEN&&event.type!=UHID_CLOSE;
}
int main(int argc,char **argv)
{
    struct uhid_event event={0};
    int fd=-1, raw=-1, ev=-1, created=0, rc=1;
    char path[128],epath[128];
    unsigned step=0;
    if (argc!=2||geteuid()!=0||!getenv("CASK_UHID_GUEST")||
        strcmp(getenv("CASK_UHID_GUEST"),"1")||strncmp(argv[1],"CaskGamepad-",12)||
        strlen(argv[1])>=sizeof(event.u.create2.uniq)) return 2;
    setvbuf(stdout,NULL,_IONBF,0);
    if (match_raw(argv[1],path,sizeof(path))!=0) return 3;
    fd=open("/dev/uhid",O_RDWR|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);
    if (fd<0){perror("open /dev/uhid");return 77;}
    event.type=UHID_CREATE2;
    snprintf((char*)event.u.create2.name,sizeof(event.u.create2.name),"CaskPort generic gamepad fixture");
    snprintf((char*)event.u.create2.phys,sizeof(event.u.create2.phys),"caskport/input0");
    snprintf((char*)event.u.create2.uniq,sizeof(event.u.create2.uniq),"%s",argv[1]);
    event.u.create2.rd_size=sizeof(descriptor);
    memcpy(event.u.create2.rd_data,descriptor,sizeof(descriptor));
    event.u.create2.bus=BUS_USB;event.u.create2.vendor=FIXTURE_VID;
    event.u.create2.product=FIXTURE_PID;event.u.create2.version=1;
    if (send_event(fd,&event)) goto done;
    created=1;
    if (wait_event(fd,UHID_START,&event,now_ms()+5000)||
        !(event.u.start.dev_flags&UHID_DEV_NUMBERED_INPUT_REPORTS)) goto done;
    raw=find_raw(argv[1],path,sizeof(path));
    if (raw<0) goto done;
    ev=find_evdev(argv[1],epath,sizeof(epath));
    if (ev<0) goto done;
    close(raw);raw=-1;close(ev);ev=-1;
    printf("READY %s %s %s\n",argv[1],path,epath);
    long long deadline=now_ms()+380000;
    for (;;)
    {
        struct pollfd pfd[2]={{.fd=fd,.events=POLLIN},{.fd=STDIN_FILENO,.events=POLLIN}};
        long long remaining=deadline-now_ms();
        if (remaining<=0) goto done;
        int n=poll(pfd,2,(int)remaining);
        if (n<0&&errno==EINTR) continue;
        if (n<=0) goto done;
        if (pfd[0].revents&POLLIN && service(fd)) goto done;
        if (pfd[1].revents&(POLLIN|POLLHUP))
        {
            char line[32];
            if (!fgets(line,sizeof(line),stdin)){rc=step==3?0:1;break;}
            char expected[32];
            snprintf(expected,sizeof(expected),"STEP %u\n",step);
            if(step>=3||strcmp(line,expected)) goto done;
            memset(&event,0,sizeof(event));event.type=UHID_INPUT2;
            event.u.input2.size=FIXTURE_LENGTH;
            memcpy(event.u.input2.data,reports[step],FIXTURE_LENGTH);
            if(send_event(fd,&event)) goto done;
            printf("FIXTURE_STATE_SENT %u %02x%02x%02x%02x\n",step,
                   reports[step][0],reports[step][1],reports[step][2],reports[step][3]);
            step++;
        }
    }
done:
    if(raw>=0)close(raw);
    if(ev>=0)close(ev);
    if(created)
    {
        memset(&event,0,sizeof(event));event.type=UHID_DESTROY;
        if(send_event(fd,&event)||wait_event(fd,UHID_STOP,&event,now_ms()+5000))rc=8;
        else puts("UHID_DESTROY_PASS");
    }
    close(fd);
    long long end=now_ms()+5000;
    while(match_raw(argv[1],path,sizeof(path))>0&&now_ms()<end)usleep(50000);
    if(match_raw(argv[1],path,sizeof(path))!=0)rc=9;
    else puts("FIXTURE_SERIAL_GONE");
    return rc;
}
