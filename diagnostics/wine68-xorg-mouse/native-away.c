#include <X11/Xlib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>

static int geometry(Display *d, Window w, int *x, int *y, int *width, int *height)
{
    XWindowAttributes attrs;
    Window child;
    if (!XGetWindowAttributes(d,w,&attrs) || attrs.map_state!=IsViewable ||
        !attrs.override_redirect || !XTranslateCoordinates(d,w,DefaultRootWindow(d),0,0,x,y,&child))
        return 0;
    *width=attrs.width; *height=attrs.height;
    return *width>0 && *height>0;
}

static int pointer_witness(Display *d,Window w,int *rx,int *ry,int *wx,int *wy)
{
    Window root=DefaultRootWindow(d), root_return, child, focus;
    int revert, dummyx,dummyy,width,height;
    unsigned mask;
    if (!geometry(d,w,&dummyx,&dummyy,&width,&height)) return 0;
    XGetInputFocus(d,&focus,&revert);
    if (!XQueryPointer(d,root,&root_return,&child,rx,ry,&dummyx,&dummyy,&mask) ||
        root_return!=root || child!=w || focus!=w) return 0;
    if (!XQueryPointer(d,w,&root_return,&child,&dummyx,&dummyy,wx,wy,&mask)) return 0;
    return *wx>=0 && *wy>=0 && *wx<width && *wy<height;
}

int main(int argc,char **argv)
{
    Display *d=XOpenDisplay(NULL);
    if(!d)return 2;
    if(argc==3) {
        char *end; unsigned long id;
        errno=0;id=strtoul(argv[2],&end,0);
        if(errno||*end||!id)return 3;
        Window w=(Window)id;
        int x,y,width,height,rx,ry,wx,wy;
        if(!strcmp(argv[1],"--raise")||!strcmp(argv[1],"--lower")) {
            if(!geometry(d,w,&x,&y,&width,&height))return 4;
            if(!strcmp(argv[1],"--raise"))XRaiseWindow(d,w);
            else XLowerWindow(d,w);
            XSync(d,False);
        } else if(!strcmp(argv[1],"--geometry")) {
            if(!geometry(d,w,&x,&y,&width,&height))return 5;
            printf("NATIVE_GEOMETRY %d %d %d %d\n",x,y,width,height);
        } else if(!strcmp(argv[1],"--query")) {
            if(!pointer_witness(d,w,&rx,&ry,&wx,&wy))return 6;
            printf("NATIVE_QUERY_OK %lu %d %d %d %d\n",id,rx,ry,wx,wy);
        } else return 7;
        XCloseDisplay(d); return 0;
    }
    if(argc!=1)return 8;
    int s=DefaultScreen(d);
    XSetWindowAttributes attrs={0};
    attrs.override_redirect=True;
    attrs.background_pixel=WhitePixel(d,s);
    attrs.event_mask=ButtonPressMask|ButtonReleaseMask|FocusChangeMask|StructureNotifyMask;
    Window w=XCreateWindow(d,RootWindow(d,s),620,100,300,300,0,CopyFromParent,InputOutput,
                           CopyFromParent,CWOverrideRedirect|CWBackPixel|CWEventMask,&attrs);
    XStoreName(d,w,"WINE68_INPUT_AWAY");
    XMapRaised(d,w);XFlush(d);
    for(;;){
        XEvent e;XNextEvent(d,&e);
        if(e.type==MapNotify)puts("NATIVE_READY");
        else if(e.type==FocusIn)puts("NATIVE_FOCUS 1");
        else if(e.type==FocusOut)puts("NATIVE_FOCUS 0");
        else if(e.type==ButtonPress||e.type==ButtonRelease) {
            int rx,ry,wx,wy,ok=pointer_witness(d,w,&rx,&ry,&wx,&wy);
            printf("NATIVE_BUTTON %u %s %d %d\n",e.xbutton.button,
                   e.type==ButtonPress?"down":"up",e.xbutton.send_event,
                   ok && e.xbutton.window==w);
        }
        fflush(stdout);
    }
}
