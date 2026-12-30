#!/usr/bin/env python3
"""Compile the exact applied Wayland callback in a small native contract harness.

Usage: python3 test-wayland-state-unlock.py SOURCE_ROOT [--expect-old-null-fault]
The callback body is extracted verbatim; all host/window dependencies are mocked.
This is a source-contract witness, not a Wine/Wayland runtime test.
"""
import argparse
from pathlib import Path
import resource
import signal
import subprocess
import tempfile

PREFIX=r'''
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
typedef int BOOL;
typedef unsigned int UINT, DWORD;
typedef void *HWND;
typedef struct { int left,top,right,bottom; } RECT;
#define TRUE 1
#define FALSE 0
#define GWL_STYLE (-16)
#define WS_VISIBLE 0x10000000
#define WS_POPUP 0x80000000u
#define WS_CHILD 0x40000000
#define WS_DISABLED 0x08000000
#define WS_MINIMIZE 0x20000000
#define SC_RESTORE 0xf120
#define MAKELONG(low,high) ((low)|((high)<<16))
#define SWP_NOSIZE 1
#define SWP_NOOWNERZORDER 0x200
#define SWP_NOZORDER 4
#define SWP_NOACTIVATE 0x10
#define WAYLAND_SURFACE_CONFIG_STATE_FULLSCREEN 1
#define TRACE(...) do {} while(0)
struct wl_list { struct wl_list *next,*prev; };
#define wl_container_of(p,s,m) ((typeof(s))((char *)(p)-offsetof(typeof(*(s)),m)))
struct surface_output { struct {int physical_x,physical_y;} current; };
struct surface_output_entry { struct wl_list entry; struct surface_output *output; };
struct wayland_surface { struct wl_list output_list; struct {unsigned state;} window; };
struct wayland_win_data {
    UINT state_update_cmd,state_update_swp_flags;
    RECT state_update_rect;
    HWND state_update_foreground;
    struct wayland_surface *wayland_surface;
};
struct wayland_keyboard { int mutex; HWND focused_hwnd; };
static struct {struct wayland_keyboard keyboard;} process_wayland;
static struct wayland_win_data pending;
static unsigned queries, gets, releases, locks;
static DWORD style;
static HWND old_fg;
static BOOL exists;
static DWORD NtUserGetWindowLongW(HWND hwnd,int key) { assert(hwnd && key==GWL_STYLE); ++queries; return style; }
static HWND NtUserGetForegroundWindow(void) { ++queries; return old_fg; }
static HWND NtUserGetDesktopWindow(void) { ++queries; return (HWND)(uintptr_t)40; }
static void SetRectEmpty(RECT *r) { memset(r,0,sizeof(*r)); }
static void SetRect(RECT *r,int a,int b,int c,int d) { *r=(RECT){a,b,c,d}; }
static void OffsetRect(RECT *r,int x,int y) {r->left+=x;r->right+=x;r->top+=y;r->bottom+=y;}
static struct wayland_win_data *wayland_win_data_get(HWND h) { assert(h); ++gets; return exists?&pending:NULL; }
static void wayland_win_data_release(struct wayland_win_data *d) { assert(d==&pending);++releases; }
static void pthread_mutex_lock(int *m) {assert(m==&process_wayland.keyboard.mutex);++locks;}
static void pthread_mutex_unlock(int *m) {assert(m==&process_wayland.keyboard.mutex);}
static BOOL wayland_surface_is_toplevel(struct wayland_surface *s) {return !!s;}
static BOOL wl_list_empty(struct wl_list *l) {return l->next==l;}
'''
MAIN=r'''
static HWND wnd=(HWND)(uintptr_t)20;
static HWND fg=(HWND)(uintptr_t)30;
static HWND got_fg;
static UINT cmd,flags;
static RECT rect;
static void reset(void)
{
    memset(&pending,0,sizeof(pending));queries=gets=releases=locks=0;
    style=0;exists=TRUE;old_fg=NULL;
    process_wayland.keyboard.focused_hwnd=NULL;
    cmd=flags=99;rect=(RECT){1,2,3,4};got_fg=fg;
}
static BOOL get(void) {return WAYLAND_GetWindowStateUpdates(wnd,&cmd,&flags,&rect,&got_fg);}
int main(int argc,char **argv)
{
    if(argc!=2)return 2;
    if(!strcmp(argv[1],"null"))
    {
        reset();
        pending.state_update_cmd=11;pending.state_update_foreground=fg;
        assert(!WAYLAND_GetWindowStateUpdates(wnd,NULL,NULL,NULL,NULL));
        assert(!queries && !gets && !releases && !locks);
        assert(pending.state_update_cmd==11 && pending.state_update_foreground==fg);
    }
    else if(!strcmp(argv[1],"missing"))
    {
        reset();exists=FALSE;
        assert(!get());
        assert(!cmd && !flags && !got_fg && !rect.left && !rect.top && !rect.right && !rect.bottom);
        assert(queries==2 && gets==1 && !releases && !locks);
    }
    else if(!strcmp(argv[1],"pending"))
    {
        reset();pending.state_update_cmd=11;pending.state_update_swp_flags=12;
        pending.state_update_rect=(RECT){1,2,10,20};pending.state_update_foreground=fg;
        assert(get());
        assert(cmd==11 && flags==12 && got_fg==fg);
        assert(rect.left==1 && rect.top==2 && rect.right==10 && rect.bottom==20);
        assert(!pending.state_update_cmd && !pending.state_update_swp_flags && !pending.state_update_foreground);
        assert(!pending.state_update_rect.left && !pending.state_update_rect.top && !pending.state_update_rect.right && !pending.state_update_rect.bottom);
        assert(queries==2 && gets==1 && releases==1 && !locks);
        assert(!get()); assert(!cmd && !flags && !got_fg);
    }
    else if(!strcmp(argv[1],"visible-focus"))
    {
        reset();style=WS_VISIBLE|WS_MINIMIZE;old_fg=fg;process_wayland.keyboard.focused_hwnd=wnd;
        assert(get());
        assert(cmd==MAKELONG(SC_RESTORE,1) && !flags && got_fg==wnd);
        assert(queries==2 && gets==1 && releases==1 && locks==1);
    }
    else if(!strcmp(argv[1],"output"))
    {
        struct surface_output out={.current={110,220}};
        struct surface_output_entry ent={.output=&out};
        struct wayland_surface surf={0};
        reset();style=WS_VISIBLE;
        surf.output_list.next=&ent.entry;
        pending.wayland_surface=&surf;
        assert(get());
        assert(!cmd && flags==(SWP_NOSIZE|SWP_NOOWNERZORDER|SWP_NOZORDER|SWP_NOACTIVATE));
        assert(rect.left==110 && rect.top==220 && rect.right==111 && rect.bottom==221);
        assert(queries==2 && gets==2 && releases==2 && locks==1);
    }
    else return 2;
    return 0;
}
'''

def extract(path):
    src=path.read_text()
    begin=src.index("BOOL WAYLAND_GetWindowStateUpdates(")
    end=src.index("\nBOOL ",begin+1)
    body=src[begin:end].strip()
    assert body.endswith("}") and body.count("WAYLAND_GetWindowStateUpdates(")==1
    return body

def main():
    p=argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("--expect-old-null-fault",action="store_true")
    a=p.parse_args()
    # A deliberate fault is part of the isolated old-function red control:
    # do not leave a core dump or report a crashed real Wine daemon.
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); c=root/"probe.c"; exe=root/"probe"
        c.write_text(PREFIX+extract(a.source/"dlls/winewayland.drv/window.c")+"\n"+MAIN)
        subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-O0",str(c),"-o",str(exe)],check=True)
        for case in ("missing","pending","visible-focus","output","null"):
            rc=subprocess.run([str(exe),case],timeout=10).returncode
            expected=-signal.SIGSEGV if case=="null" and a.expect_old_null_fault else 0
            print(case,"exit",rc,"expected",expected,flush=True)
            if rc!=expected:raise SystemExit(1)

if __name__=="__main__":
    main()
