#include <X11/Xlib.h>
#include <X11/Xatom.h>
#include <X11/Xutil.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>

static int geometry(Display *d, Window w, int *x, int *y, int *width, int *height)
{
    XWindowAttributes attrs;
    Window child;
    if (!XGetWindowAttributes(d,w,&attrs) || attrs.map_state!=IsViewable ||
        attrs.override_redirect || !XTranslateCoordinates(d,w,DefaultRootWindow(d),0,0,x,y,&child))
        return 0;
    *width=attrs.width; *height=attrs.height;
    return *width>0 && *height>0;
}

static Window active_window(Display *d)
{
    Atom property=XInternAtom(d,"_NET_ACTIVE_WINDOW",True),type=None;
    int format=0;
    unsigned long n=0,after=0;
    unsigned char *bytes=NULL;
    Window w=None;
    if(property!=None && XGetWindowProperty(d,DefaultRootWindow(d),property,0,1,False,
        XA_WINDOW,&type,&format,&n,&after,&bytes)==Success &&
        type==XA_WINDOW && format==32 && n==1 && after==0 && bytes)
        w=*(Window *)bytes;
    if(bytes)XFree(bytes);
    return w;
}

/* Inspect the actual Wine top-level and focus relationship without changing
 * any WM hint or activation behavior. X focus may be a child of the client. */
static int describe(Display *d,Window w)
{
    XWindowAttributes attrs;
    Window root,parent,*children=NULL,focus,active,current;
    unsigned int count=0;
    int revert,within=0,input=-1,take_focus=0,n=0;
    Atom *protocols=NULL, take=XInternAtom(d,"WM_TAKE_FOCUS",False);
    XWMHints *hints;
    if(!XGetWindowAttributes(d,w,&attrs) || !XQueryTree(d,w,&root,&parent,&children,&count))return 0;
    if(children)XFree(children);
    hints=XGetWMHints(d,w);
    if(hints){if(hints->flags&InputHint)input=hints->input;XFree(hints);}
    if(XGetWMProtocols(d,w,&protocols,&n)){
        for(int i=0;i<n;i++)if(protocols[i]==take)take_focus=1;
        XFree(protocols);
    }
    XGetInputFocus(d,&focus,&revert);active=active_window(d);
    current=focus;
    for(unsigned i=0;i<32 && current!=None && current!=PointerRoot;i++){
        Window next,ignore;Window *c=NULL;unsigned int nc;
        if(current==w){within=1;break;}
        if(!XQueryTree(d,current,&ignore,&next,&c,&nc))break;
        if(c)XFree(c);
        if(next==current)break;
        current=next;
    }
    printf("WINE_X11_WINDOW %lu override %d viewable %d parent %lu input_hint %d take_focus %d active %lu focus %lu within %d\n",
           (unsigned long)w,attrs.override_redirect,attrs.map_state==IsViewable,
           (unsigned long)parent,input,take_focus,(unsigned long)active,(unsigned long)focus,within);
    return 1;
}

static int pointer_witness(Display *d,Window w,int *rx,int *ry,int *wx,int *wy,Window *frame,int require_focus)
{
    Window root=DefaultRootWindow(d), root_return, child, focus, current;
    int revert, dummyx,dummyy,width,height,found=0;
    unsigned mask;
    if (!geometry(d,w,&dummyx,&dummyy,&width,&height)) return 0;
    XGetInputFocus(d,&focus,&revert);
    if (require_focus && (focus!=w || active_window(d)!=w)) return 0;
    if (!XQueryPointer(d,root,&root_return,&child,rx,ry,&dummyx,&dummyy,&mask) ||
        root_return!=root || child==None) return 0;
    *frame=child;
    /* A managed client is reparented by fvwm. Root child is its frame;
     * recursively query the live pointer path, not merely frame geometry. */
    current=child;
    for(unsigned i=0;i<32 && current!=None;i++) {
        if(current==w){found=1;break;}
        if(!XQueryPointer(d,current,&root_return,&child,&dummyx,&dummyy,wx,wy,&mask))return 0;
        current=child;
    }
    if(!found || !XQueryPointer(d,w,&root_return,&child,&dummyx,&dummyy,wx,wy,&mask))return 0;
    return *wx>=0 && *wy>=0 && *wx<width && *wy<height;
}

int main(int argc,char **argv)
{
    Display *d=XOpenDisplay(NULL);
    if(!d)return 2;
    if(argc==3 && strcmp(argv[1],"--window")) {
        char *end; unsigned long id;
        errno=0;id=strtoul(argv[2],&end,0);
        if(errno||*end||!id)return 3;
        Window w=(Window)id, frame=None;
        int x,y,width,height,rx,ry,wx,wy;
        if(!strcmp(argv[1],"--geometry")) {
            if(!geometry(d,w,&x,&y,&width,&height))return 5;
            printf("NATIVE_GEOMETRY %d %d %d %d\n",x,y,width,height);
        } else if(!strcmp(argv[1],"--describe")) {
            if(!describe(d,w))return 9;
        } else if(!strcmp(argv[1],"--query")) {
            if(!pointer_witness(d,w,&rx,&ry,&wx,&wy,&frame,1))return 6;
            printf("NATIVE_QUERY_OK %lu %d %d %d %d focus %lu active %lu root-child %lu\n",
                   id,rx,ry,wx,wy,id,id,(unsigned long)frame);
        } else if(!strcmp(argv[1],"--hit")) {
            Window focus;int revert;
            if(!pointer_witness(d,w,&rx,&ry,&wx,&wy,&frame,0))return 10;
            XGetInputFocus(d,&focus,&revert);
            printf("NATIVE_HIT %lu %d %d %d %d focus %lu active %lu root-child %lu\n",
                   id,rx,ry,wx,wy,(unsigned long)focus,(unsigned long)active_window(d),(unsigned long)frame);
        } else return 7;
        XCloseDisplay(d); return 0;
    }
    const char *title="WINE68_INPUT_AWAY";
    if(argc==3 && !strcmp(argv[1],"--window") && !strcmp(argv[2],"WINE68_INPUT_PREFLIGHT"))
        title=argv[2];
    else if(argc!=1)return 8;
    int s=DefaultScreen(d);
    Window w=XCreateSimpleWindow(d,RootWindow(d,s),620,100,300,300,0,BlackPixel(d,s),WhitePixel(d,s));
    XSizeHints hints={0};hints.flags=USPosition|USSize;hints.x=620;hints.y=100;hints.width=300;hints.height=300;
    XSetWMNormalHints(d,w,&hints);
    XStoreName(d,w,title);
    XSelectInput(d,w,ButtonPressMask|ButtonReleaseMask|FocusChangeMask|StructureNotifyMask);
    XMapWindow(d,w);XFlush(d);
    for(;;){
        XEvent e;XNextEvent(d,&e);
        if(e.type==MapNotify)puts("NATIVE_READY");
        else if(e.type==FocusIn)puts("NATIVE_FOCUS 1");
        else if(e.type==FocusOut)puts("NATIVE_FOCUS 0");
        else if(e.type==ButtonPress||e.type==ButtonRelease) {
            int rx,ry,wx,wy; Window frame;
            int ok=pointer_witness(d,w,&rx,&ry,&wx,&wy,&frame,1);
            printf("NATIVE_BUTTON %u %s %d %d\n",e.xbutton.button,
                   e.type==ButtonPress?"down":"up",e.xbutton.send_event,
                   ok && e.xbutton.window==w);
        }
        fflush(stdout);
    }
}
