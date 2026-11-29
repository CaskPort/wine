#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <X11/extensions/Xcomposite.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned int channel(unsigned long pixel, unsigned long mask)
{
    if (!mask) return 0;
    while (!(mask & 1)) { mask >>= 1; pixel >>= 1; }
    return (unsigned int)(((pixel & mask) * 255 + mask/2) / mask);
}
static int close_to(unsigned int n, int expected) { return abs((int)n - expected) <= 5; }

static int sample(Display *d, Window w, const char *label, int preflight)
{
    const int x[]={150,250,350,450};
    const int expected[][3]={{0,0,255},{0,0,255},{128,0,127},{0,0,0}};
    XWindowAttributes a;
    if (!XGetWindowAttributes(d,w,&a)) return 2;
    XImage *im=XGetImage(d,w,x[0],210,x[3]-x[0]+1,1,AllPlanes,ZPixmap);
    if (!im) return 2;
    int backdrop=0, all=1;
    for (int i=0;i<4;i++) {
        unsigned long p=XGetPixel(im,x[i]-x[0],0);
        unsigned int rgb[]={channel(p,a.visual->red_mask),channel(p,a.visual->green_mask),
                            channel(p,a.visual->blue_mask)};
        const int *want=expected[preflight?0:i];
        int ok=close_to(rgb[0],want[0])&&close_to(rgb[1],want[1])&&close_to(rgb[2],want[2]);
        if (!i) backdrop=ok;
        all &= ok;
        printf("%s x=%d rgb=%u,%u,%u expected=%d,%d,%d match=%d depth=%d\n",label,x[i],
            rgb[0],rgb[1],rgb[2],want[0],want[1],want[2],ok,a.depth);
    }
    XDestroyImage(im);
    return !backdrop?2:!all;
}
static int report(Display *d,XErrorEvent *e)
{
    char msg[128];
    XGetErrorText(d,e->error_code,msg,sizeof(msg));
    fprintf(stderr,"X11 error: %s\n",msg);
    return 0;
}
int main(int argc,char **argv)
{
    Display *d=XOpenDisplay(NULL);
    if (!d || argc!=2) return 2;
    XSetErrorHandler(report);
    Window root=DefaultRootWindow(d);
    if (!strcmp(argv[1],"backdrop")) {
        XSetWindowAttributes a={0};
        XColor blue;
        if (!XParseColor(d,DefaultColormap(d,DefaultScreen(d)),"#0000ff",&blue) ||
            !XAllocColor(d,DefaultColormap(d,DefaultScreen(d)),&blue)) return 2;
        a.background_pixel=blue.pixel;
        a.override_redirect=True;
        Window w=XCreateWindow(d,root,0,0,800,600,0,CopyFromParent,InputOutput,CopyFromParent,
                               CWBackPixel|CWOverrideRedirect,&a);
        XStoreName(d,w,"cask-alpha-blue-backdrop");
        XMapWindow(d,w); XSync(d,False);
        for (;;) { XEvent event; XNextEvent(d,&event); }
    }
    char sel[32];
    snprintf(sel,sizeof(sel),"_NET_WM_CM_S%d",DefaultScreen(d));
    Window manager=XGetSelectionOwner(d,XInternAtom(d,sel,False));
    int ev, err, major, minor;
    if (!manager || !XCompositeQueryExtension(d,&ev,&err) ||
        !XCompositeQueryVersion(d,&major,&minor) || (major==0 && minor<3)) return 2;
    const int preflight=!strcmp(argv[1],"preflight");
    if (!preflight && strcmp(argv[1],"verify")) return 2;
    /* xcompmgr paints either to the root or to the Composite overlay.
       Select the painted surface using all four independent blue samples
       before launching Wine. Pass that exact source back into verification. */
    const char *which=getenv("CASK_CAPTURE");
    if (!which || (strcmp(which,"root") && strcmp(which,"overlay"))) return 2;
    printf("compositor_owner=0x%lx composite=%d.%d\n",manager,major,minor);
    Window capture=!strcmp(which,"root")?root:XCompositeGetOverlayWindow(d,root);
    if (!capture) return 2;
    int rc=sample(d,capture,which,preflight);
    if (capture!=root) XCompositeReleaseOverlayWindow(d,root);
    XCloseDisplay(d);
    return rc;
}
