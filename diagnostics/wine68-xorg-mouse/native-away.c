#include <X11/Xlib.h>
#include <stdio.h>
int main(void)
{
    Display *d=XOpenDisplay(NULL);
    if(!d)return 2;
    int s=DefaultScreen(d);
    Window w=XCreateSimpleWindow(d,RootWindow(d,s),620,100,300,300,1,BlackPixel(d,s),WhitePixel(d,s));
    XStoreName(d,w,"WINE68_INPUT_AWAY");
    XSelectInput(d,w,ButtonPressMask|ButtonReleaseMask|FocusChangeMask|StructureNotifyMask);
    XMapWindow(d,w);XFlush(d);
    for(;;){
        XEvent e;XNextEvent(d,&e);
        if(e.type==MapNotify)puts("NATIVE_READY");
        else if(e.type==FocusIn)puts("NATIVE_FOCUS 1");
        else if(e.type==FocusOut)puts("NATIVE_FOCUS 0");
        else if(e.type==ButtonPress||e.type==ButtonRelease)
            printf("NATIVE_BUTTON %u %s %d\n",e.xbutton.button,e.type==ButtonPress?"down":"up",e.xbutton.send_event);
        fflush(stdout);
    }
}
