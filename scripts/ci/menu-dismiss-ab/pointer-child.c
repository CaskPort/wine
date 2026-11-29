#include <X11/Xlib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv)
{
    Display *d = XOpenDisplay(NULL);
    if (!d || (argc != 1 && argc != 3)) return 2;
    unsigned long requested = 0;
    if (argc == 3)
    {
        char *end;
        if (strcmp(argv[1], "unmap-fixture-inputonly") ||
            !getenv("CASK_PRIVATE_TEST_DISPLAY") ||
            strcmp(getenv("CASK_PRIVATE_TEST_DISPLAY"), DisplayString(d))) return 2;
        requested = strtoul(argv[2], &end, 16);
        if (!requested || *end) return 2;
    }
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
        if (!child)
        {
            if (requested)
            {
                /* Only the observed override-redirect InputOnly child of the
                   disposable Xvfb root. Never unmap a UI or a foreign display. */
                if (w != requested || depth != 1 || a.class != InputOnly ||
                    !a.override_redirect || a.map_state != IsViewable ||
                    !((a.width == 1024 && a.height == 768 && !a.x && !a.y) ||
                      (a.width == 976 && a.height == 720 && a.x == 24 && a.y == 24))) return 2;
                XUnmapWindow(d, w);
                XSync(d, False);
                if (!XGetWindowAttributes(d, w, &a) || a.map_state != IsUnmapped) return 2;
                printf("unmapped=0x%lx\n", w);
            }
            XCloseDisplay(d);
            return 0;
        }
        w = child;
    }
    return 2;
}
