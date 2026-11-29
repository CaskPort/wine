#include <X11/Xlib.h>
#include <stdio.h>

int main(void)
{
    Display *d = XOpenDisplay(NULL);
    if (!d) return 2;
    Window w = DefaultRootWindow(d), root, child;
    for (int depth = 0; depth < 20; ++depth)
    {
        int x, y, wx, wy;
        unsigned int mask;
        XWindowAttributes a;
        if (!XGetWindowAttributes(d, w, &a) ||
            !XQueryPointer(d, w, &root, &child, &x, &y, &wx, &wy, &mask)) return 2;
        printf("xid=0x%lx class=%s map=%d override=%d geom=%dx%d+%d+%d pointer=%d,%d child=0x%lx\n",
            w, a.class == InputOnly ? "InputOnly" : "InputOutput", a.map_state,
            a.override_redirect, a.width, a.height, a.x, a.y, x, y, child);
        if (!child) { XCloseDisplay(d); return 0; }
        w = child;
    }
    return 2;
}
