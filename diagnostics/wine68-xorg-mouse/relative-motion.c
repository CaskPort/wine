#define _POSIX_C_SOURCE 200809L
#include <X11/Xlib.h>
#include <X11/extensions/XInput2.h>
#include <X11/extensions/XTest.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
static int move_arg(const char *s,int *out)
{
    char *end;long value;errno=0;value=strtol(s,&end,10);
    if(errno||*end||value < -50||value>50||!value)return 0;
    *out=(int)value;return 1;
}
static int pointer(Display *d,int *x,int *y)
{
    Window root=DefaultRootWindow(d),rr,child;int wx,wy;unsigned state;
    return XQueryPointer(d,root,&rr,&child,x,y,&wx,&wy,&state)&&rr==root;
}
int main(int argc,char **argv)
{
    Display *d=XOpenDisplay(NULL);
    if(!d)return 2;
    if(argc==4&&!strcmp(argv[1],"move")){
        int x,y,bx,by,ax,ay,event,error,major,minor;
        if(!move_arg(argv[2],&x)||!move_arg(argv[3],&y))return 3;
        if(!XTestQueryExtension(d,&event,&error,&major,&minor)||!pointer(d,&bx,&by))return 4;
        if(!XTestFakeRelativeMotionEvent(d,x,y,CurrentTime))return 5;
        XSync(d,False);
        if(!pointer(d,&ax,&ay))return 6;
        printf("XTEST_RELATIVE_SENT %d %d %d %d %d %d\n",x,y,bx,by,ax,ay);
        XCloseDisplay(d);return 0;
    }
    if(argc!=2||strcmp(argv[1],"monitor"))return 7;
    int opcode,event,error,major=2,minor=2;
    if(!XQueryExtension(d,"XInputExtension",&opcode,&event,&error)||
       XIQueryVersion(d,&major,&minor)!=Success||major!=2||minor<1)return 8;
    unsigned char bits[XIMaskLen(XI_RawMotion)]={0};
    XIEventMask mask={XIAllMasterDevices,sizeof(bits),bits};
    XISetMask(bits,XI_RawMotion);
    if(XISelectEvents(d,DefaultRootWindow(d),&mask,1)!=Success)return 9;
    XSync(d,False);
    printf("XI2_RAW_MOTION_READY %d %d\n",major,minor);fflush(stdout);
    for(;;){
        XEvent ev;XNextEvent(d,&ev);
        if(ev.type!=GenericEvent||ev.xcookie.extension!=opcode||ev.xcookie.evtype!=XI_RawMotion)continue;
        if(!XGetEventData(d,&ev.xcookie))return 10;
        XIRawEvent *r=ev.xcookie.data;
        if(r->valuators.mask_len<0||r->valuators.mask_len>16){XFreeEventData(d,&ev.xcookie);return 11;}
        printf("RAW_MOTION %d %d %lu %d",r->deviceid,r->sourceid,(unsigned long)r->time,r->flags);
        int value=0;
        for(int axis=0;axis<r->valuators.mask_len*8;axis++){
            if(!XIMaskIsSet(r->valuators.mask,axis))continue;
            if(!r->raw_values){XFreeEventData(d,&ev.xcookie);return 12;}
            printf(" %d=%.17g",axis,r->raw_values[value++]);
        }
        fputc('\n',stdout);fflush(stdout);
        XFreeEventData(d,&ev.xcookie);
    }
}
