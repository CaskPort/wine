#!/usr/bin/env python3
"""Extract actual server root state/authorization and win32u tracking bodies.
Host focus/clock and Windows coordinate APIs are mocked, not real runtime.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

def extract(text,name):
    pattern=(r"(?m)^DECL_HANDLER\("+name+r"\)\s*\{" if name.startswith(("set_window_host_","get_window_host_"))
             else r"(?m)^(?:static )?(?:void|BOOL(?: WINAPI)?|HWND|struct host_pointer_focus) "+name+r"\([^;]*?\)\s*\{")
    m=re.search(pattern,text,re.S)
    assert m,name
    i=m.end();depth=1
    while depth:
        if text[i]=="{":depth+=1
        if text[i]=="}":depth-=1
        i+=1
    return text[m.start():i]

def main():
    p=argparse.ArgumentParser();p.add_argument("root",type=Path)
    p.add_argument("--print-source",action="store_true")
    a=p.parse_args()
    server=(a.root/"server/window.c").read_text()
    protocol=(a.root/"server/protocol.def").read_text()
    driver=(a.root/"dlls/winewayland.drv/wayland_pointer.c").read_text()
    surface=(a.root/"dlls/winewayland.drv/wayland_surface.c").read_text()
    inp=(a.root/"dlls/win32u/input.c").read_text()
    header=(a.root/"dlls/win32u/ntuser_private.h").read_text()
    assert "win->host_pointer_surface = 0;" in server and "win->host_pointer_leave_generation = 0;" in server
    assert "win->handle != req->root" in server and "win->thread->process != current->process" in server
    assert "win->desktop != desktop" in server and "while (!is_toplevel( win )) win = win->parent;" in server
    assert "data->wayland_surface->wl_surface == wl_surface" in driver
    assert "wayland_pointer_set_host_focus(surface->hwnd, surface->serial, HOST_POINTER_REGISTER)" in surface
    assert "wayland_pointer_set_host_focus(surface->hwnd, surface->serial, HOST_POINTER_UNREGISTER)" in surface
    assert "wayland_pointer_set_host_focus(NtUserGetAncestor(parent->hwnd, GA_ROOT), 0, HOST_POINTER_UNSUPPORTED)" in surface
    assert "if (!is_current_thread_window( info->hwndTrack ))" in inp
    assert "send_notify_message( info->hwndTrack, WM_WINE_TRACKMOUSEEVENT" in inp
    assert "if (parent_changed) host_pointer_reparent( win );" in server
    assert surface.count("wayland_pointer_set_host_focus(surface->hwnd, surface->serial, HOST_POINTER_NATIVE_ROLE)") == 3
    enum=protocol[protocol.index("enum host_pointer_focus_state\n{"):protocol.index("@REQ(set_window_host_pointer_focus)")].strip()
    tracking=header[header.index("struct mouse_tracking_info\n{"):header.index("/* internal per-thread data */")]
    host=inp[inp.index("struct host_pointer_focus\n{"):inp.index("static struct host_pointer_focus query_host_pointer_focus")]
    names=["check_mouse_leave","query_host_pointer_focus","host_tracking_lost",
           "stop_mouse_tracking","expire_host_mouse_tracking","get_mouse_window",
           "update_mouse_tracking_info","NtUserTrackMouseEvent"]
    code=HEAD+enum+"\n"+tracking+host+STUB1+"\n".join(extract(server,n) for n in
        ["note_native_host_role","host_pointer_reparent","set_host_pointer_state","set_window_host_pointer_focus","get_window_host_pointer_focus"])+STUB2+"\n".join(extract(inp,n) for n in names)+CASES
    if a.print_source:print(code);return
    with tempfile.TemporaryDirectory(prefix="host-focus-contract.") as tmp:
        exe=Path(tmp)/"test"
        subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-Wno-unused-parameter","-x","c","-","-o",str(exe)],input=code,text=True,check=True)
        subprocess.run([str(exe)],check=True)

HEAD=r'''
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int BOOL;
typedef int INT;
typedef unsigned DWORD;
typedef uint64_t UINT64;
typedef long LONG;
typedef uintptr_t HWND;
typedef struct { LONG x,y; } POINT;
typedef struct {unsigned cbSize,dwFlags; HWND hwndTrack; unsigned dwHoverTime;} TRACKMOUSEEVENT;
#define TRUE 1
#define FALSE 0
#define TME_HOVER 1
#define TME_LEAVE 2
#define TME_NONCLIENT 0x10
#define TME_QUERY 0x40000000
#define TME_CANCEL 0x80000000
#define HOVER_DEFAULT (~0u)
#define SPI_GETMOUSEHOVERTIME 1
#define SPI_GETMOUSEHOVERWIDTH 2
#define SPI_GETMOUSEHOVERHEIGHT 3
#define HTCLIENT 1
#define HTNOWHERE 0
#define HTCAPTION 2
#define WM_MOUSELEAVE 0x2a3
#define WM_NCMOUSELEAVE 0x2a2
#define WM_MOUSEHOVER 0x2a1
#define WM_NCMOUSEHOVER 0x2a0
#define WM_WINE_TRACKMOUSEEVENT 0x8000000c
#define SYSTEM_TIMER_TRACK_MOUSE 0xffff
#define ERROR_INVALID_PARAMETER 87
#define ERROR_INVALID_WINDOW_HANDLE 1400
#define STATUS_ACCESS_DENIED 5
#define STATUS_INVALID_PARAMETER 87
#define WINAPI
#define __int64 long long
#define TRACE(...) ((void)0)
#define WARN(...) ((void)0)
#define FIXME(...) ((void)0)
#define MAKELPARAM(a,b) ((unsigned long)(a)|((unsigned long)(b)<<16))
#define abs labs
#undef NULL
#define NULL 0
'''
STUB1=r'''
struct process {int id;};
struct thread {struct process *process;};
struct desktop {int id;};
struct window {
 struct window *parent;
 struct thread *thread;
 struct desktop *desktop;
 bool host_pointer_native_subtree,is_orphan;
 unsigned int handle,host_pointer_focus,host_pointer_surface;
 unsigned __int64 host_pointer_leave_generation;
};
struct set_window_host_pointer_focus_request {unsigned root,surface,state;};
struct set_window_host_pointer_focus_reply {int unused;};
struct get_window_host_pointer_focus_request {unsigned handle;};
struct get_window_host_pointer_focus_reply {unsigned root,state; unsigned __int64 leave_generation;};
#define DECL_HANDLER(name) static void name(const struct name##_request *req,struct name##_reply *reply)
static struct process process_a={1},process_b={2};
static struct thread owner={&process_a},child_owner={&process_b},*current=&owner;
static struct desktop desk={1},other_desk={2},*caller_desktop=&desk;
static struct window desktop,root,child,popup,root_new;
static unsigned error_code;
static void set_error(unsigned code){error_code=code;}
static struct window *get_window(unsigned handle)
{
 struct window *windows[]={&root,&child,&popup,&root_new,&desktop};
 for(unsigned i=0;i<sizeof(windows)/sizeof(windows[0]);++i)
     if(windows[i]->handle && (windows[i]->handle==handle || (windows[i]->handle&0xffff)==handle))return windows[i];
 return NULL;
}
static int is_toplevel(const struct window *w){return !w->parent || !w->parent->parent;}
static int is_orphan_window(struct window *w){do if(w->is_orphan)return 1;while((w=w->parent));return 0;}
static struct desktop *get_thread_desktop(struct thread *t,unsigned flags){return caller_desktop;}
static void release_object(void *o){}
'''
STUB2=r'''
static unsigned setter(unsigned handle,unsigned token,unsigned state)
{
 struct set_window_host_pointer_focus_request req={handle,token,state};
 struct set_window_host_pointer_focus_reply reply={0};
 error_code=0;set_window_host_pointer_focus(&req,&reply);return error_code;
}
static struct get_window_host_pointer_focus_reply getter(unsigned handle)
{
 struct get_window_host_pointer_focus_request req={handle};
 struct get_window_host_pointer_focus_reply reply={0};
 error_code=0;get_window_host_pointer_focus(&req,&reply);return reply;
}
#define SERVER_START_REQ(name) { struct name##_request request={0}; struct name##_reply response={0}; struct name##_request *req=&request; struct name##_reply *reply=&response;
#define SERVER_END_REQ }
#define wine_server_call(req) (error_code=0,get_window_host_pointer_focus(req,reply),error_code)
#define wine_server_user_handle(h) ((unsigned)(h))
#define wine_server_ptr_handle(h) ((HWND)(h))
static struct mouse_tracking_info tracks[2];
static unsigned track_index,leave_count,ncleave_count,hover_count,timer_kills,timer_sets;
static HWND last_target,coordinate_hwnd,cap;
static INT coordinate_hit;
static POINT coordinate_pos;
static struct mouse_tracking_info *get_mouse_tracking_info(void){return &tracks[track_index];}
static HWND get_capture(void){return cap;}
static BOOL NtUserGetCursorPos(POINT *p){*p=coordinate_pos;return TRUE;}
static HWND window_from_point(HWND hwnd,POINT p,INT *hit,BOOL recurse){*hit=coordinate_hit;return coordinate_hwnd;}
static BOOL is_window(HWND hwnd){return get_window(hwnd)!=NULL;}
static BOOL is_current_thread_window(HWND hwnd){return TRUE;}
static BOOL send_notify_message(HWND hwnd,unsigned msg,unsigned flags,unsigned delay,BOOL ansi){abort();}
static void RtlSetLastWin32Error(unsigned e){error_code=e;}
static void NtUserKillSystemTimer(HWND hwnd,unsigned timer){timer_kills++;}
static void NtUserSetSystemTimer(HWND hwnd,unsigned timer,unsigned time){timer_sets++;}
static void NtUserSystemParametersInfo(unsigned action,unsigned a,void *p,unsigned flags)
{
 *(unsigned*)p=action==SPI_GETMOUSEHOVERTIME?400:4;
}
static void screen_to_client(HWND hwnd,POINT *p){}
static unsigned get_key_state(void){return 0;}
static void NtUserPostMessage(HWND hwnd,unsigned msg,unsigned wp,unsigned long lp)
{
 last_target=hwnd;
 if(msg==WM_MOUSELEAVE)leave_count++;
 else if(msg==WM_NCMOUSELEAVE)ncleave_count++;
 else if(msg==WM_MOUSEHOVER||msg==WM_NCMOUSEHOVER)hover_count++;
 else abort();
}
'''
CASES=r'''
static unsigned checks;
#define C(cond,label) do{++checks;if(!(cond)){fprintf(stderr,"FAIL %s\n",label);return 1;}printf("PASS %s\n",label);}while(0)
static void reset(void)
{
 desktop=(struct window){.handle=0x10001,.thread=&owner,.desktop=&desk};
 root=(struct window){.parent=&desktop,.handle=0x20002,.thread=&owner,.desktop=&desk};
 child=(struct window){.parent=&root,.handle=0x40003,.thread=&child_owner,.desktop=&desk};
 popup=(struct window){.parent=&desktop,.handle=0x50004,.thread=&owner,.desktop=&desk};
 root_new=(struct window){.parent=&desktop,.handle=0x60002,.thread=&owner,.desktop=&desk};
 current=&owner;caller_desktop=&desk;track_index=0;cap=0;
 leave_count=ncleave_count=hover_count=timer_kills=timer_sets=0;
 memset(tracks,0,sizeof(tracks));coordinate_hwnd=root.handle;coordinate_hit=HTCLIENT;
 coordinate_pos=(POINT){100,100};last_target=0;
}
static BOOL arm(HWND hwnd,unsigned flags)
{
 TRACKMOUSEEVENT t={sizeof(t),flags,hwnd,400};return NtUserTrackMouseEvent(&t);
}
static void activate(unsigned handle,unsigned token)
{
 if(setter(handle,token,HOST_POINTER_REGISTER)||setter(handle,token,HOST_POINTER_INSIDE))abort();
}
static void outside(unsigned handle,unsigned token){if(setter(handle,token,HOST_POINTER_OUTSIDE))abort();}
static void inside(unsigned handle,unsigned token){if(setter(handle,token,HOST_POINTER_INSIDE))abort();}
int main(void)
{
 reset();activate(root.handle,11);C(arm(root.handle,TME_LEAVE),"parent registration");
 outside(root.handle,11); update_mouse_tracking_info(root.handle);
 C(leave_count==1&&last_target==root.handle&&!tracks[0].info.dwFlags,"parent actual host leave cancels stale coordinate");
 update_mouse_tracking_info(root.handle);C(leave_count==1,"repeat timer no duplicate");

 reset();activate(root.handle,12);coordinate_hwnd=child.handle;arm(child.handle,TME_LEAVE);
 outside(root.handle,12);update_mouse_tracking_info(child.handle);
 C(leave_count==1&&last_target==child.handle,"same owner child uses root state");

 reset();activate(root.handle,13);current=&child_owner;track_index=1;coordinate_hwnd=child.handle;
 arm(child.handle,TME_LEAVE);current=&owner;outside(root.handle,13);
 C(!tracks[0].info.dwFlags&&tracks[1].info.dwFlags==TME_LEAVE,"root tracker cannot stand in for separate child thread");
 current=&child_owner;update_mouse_tracking_info(child.handle);
 C(leave_count==1&&last_target==child.handle&&!tracks[1].info.dwFlags,"cross-owner child queries server root");

 reset();activate(root.handle,14);outside(root.handle,14);arm(root.handle,TME_LEAVE);
 C(leave_count==1&&!tracks[0].info.dwFlags,"registration after actual host leave not armed");

 reset();activate(root.handle,15);arm(root.handle,TME_LEAVE);
 outside(root.handle,15);inside(root.handle,15);update_mouse_tracking_info(root.handle);
 C(leave_count==1&&!tracks[0].info.dwFlags,"delayed pump quick native reentry still delivers leave");
 arm(root.handle,TME_LEAVE);update_mouse_tracking_info(root.handle);
 C(leave_count==1&&tracks[0].info.dwFlags==TME_LEAVE,"rearm after native reentry not stale");

 reset();activate(root.handle,16);arm(root.handle,TME_LEAVE);outside(root.handle,16);inside(root.handle,16);
 arm(root.handle,TME_LEAVE);
 C(leave_count==1&&tracks[0].info.dwFlags==TME_LEAVE,"rearm before timer expires old generation only");

 reset();activate(root.handle,17);arm(root.handle,TME_LEAVE|TME_HOVER);
 outside(root.handle,17);update_mouse_tracking_info(root.handle);
 C(leave_count==1&&!hover_count&&!tracks[0].info.dwFlags,"hover cancellation plus one leave");

 reset();activate(root.handle,18);arm(root.handle,TME_HOVER);
 outside(root.handle,18);update_mouse_tracking_info(root.handle);
 C(!leave_count&&!hover_count&&!tracks[0].info.dwFlags,"hover-only cancellation no unsolicited leave");

 reset();activate(root.handle,19);coordinate_hit=HTCAPTION;arm(root.handle,TME_LEAVE|TME_NONCLIENT);
 outside(root.handle,19);update_mouse_tracking_info(root.handle);
 C(!leave_count&&ncleave_count==1&&!tracks[0].info.dwFlags,"nonclient matching notification");

 reset();activate(root.handle,20);outside(root.handle,20);arm(root.handle,TME_HOVER);
 C(!tracks[0].info.dwFlags&&!hover_count&&!leave_count,"outside hover-only request ignored");

 reset();activate(root.handle,21);outside(root.handle,21);update_mouse_tracking_info(root.handle);
 C(!leave_count&&!hover_count,"unregistered no unsolicited notification");

 reset();activate(root.handle,22);coordinate_hwnd=child.handle;cap=child.handle;arm(child.handle,TME_LEAVE);
 outside(root.handle,22);update_mouse_tracking_info(child.handle);
 C(!leave_count&&tracks[0].info.dwFlags==TME_LEAVE,"capture preserves original coordinates instead of host signal");
 coordinate_hwnd=0;coordinate_hit=HTNOWHERE;update_mouse_tracking_info(child.handle);
 C(leave_count==1&&last_target==child.handle,"capture coordinate exit still handled");

 reset();arm(root.handle,TME_LEAVE);update_mouse_tracking_info(root.handle);
 C(!leave_count&&tracks[0].info.dwFlags,"unknown non-Wayland root unchanged");
 coordinate_hwnd=0;coordinate_hit=HTNOWHERE;update_mouse_tracking_info(root.handle);
 C(leave_count==1,"unknown root coordinate leave preserved");

 reset();setter(root.handle,0,HOST_POINTER_UNSUPPORTED);activate(root.handle,23);
 outside(root.handle,23);inside(root.handle,23);
 C(getter(root.handle).state==HOST_POINTER_UNSUPPORTED,"preexisting native subsurface prevents future opt-in");
 arm(root.handle,TME_LEAVE);update_mouse_tracking_info(root.handle);
 C(!leave_count&&tracks[0].info.dwFlags,"unsupported root no false leave across surface events");

 reset();activate(root.handle,24);arm(root.handle,TME_LEAVE);
 C(setter(root.handle,99,HOST_POINTER_UNREGISTER)==0&&getter(root.handle).state==HOST_POINTER_INSIDE,
   "stale role token cannot disable current root");
 setter(root.handle,24,HOST_POINTER_UNREGISTER);
 C(getter(root.handle).state==HOST_POINTER_UNSUPPORTED,"role clear loses authority monotonically");
 outside(root.handle,24);inside(root.handle,24);activate(root.handle,24); /* same wl_surface role recreated */
 C(getter(root.handle).state==HOST_POINTER_UNSUPPORTED&&getter(root.handle).leave_generation==0,
   "delayed old-role events and same-surface recreation cannot restore authority");
 activate(root.handle,25);outside(root.handle,24);outside(root.handle,25);
 update_mouse_tracking_info(root.handle);
 C(getter(root.handle).state==HOST_POINTER_UNSUPPORTED&&!leave_count&&tracks[0].info.dwFlags,
   "same-HWND new surface after role churn cannot spuriously leave");
 root.handle=0; /* destroy old full HWND, root_new is independently zero initialized */
 activate(root_new.handle,25);coordinate_hwnd=root_new.handle;stop_mouse_tracking(&tracks[0]);
 arm(root_new.handle,TME_LEAVE);outside(root_new.handle,25);outside(root_new.handle,25);
 update_mouse_tracking_info(root_new.handle);
 C(getter(root_new.handle).leave_generation==1&&leave_count==1&&last_target==root_new.handle,
   "new full HWND clears unsupported and repeated native leave increments once");

 reset();activate(root.handle,26);current=&child_owner;
 C(setter(root.handle,26,HOST_POINTER_OUTSIDE)==STATUS_ACCESS_DENIED,"foreign process cannot alter root state");
 struct get_window_host_pointer_focus_reply reply=getter(child.handle);
 C(reply.root==root.handle&&reply.state==HOST_POINTER_INSIDE,"same-desktop cross-process child resolves actual root");
 caller_desktop=&other_desk;getter(child.handle);C(error_code==STATUS_ACCESS_DENIED,"other desktop getter denied");
 caller_desktop=&desk;current=&owner;
 C(setter(root.handle&0xffff,26,HOST_POINTER_OUTSIDE)==STATUS_ACCESS_DENIED,"partial/reused handle cannot modify full root");
 outside(root.handle,26);C(getter(root_new.handle).leave_generation==0&&getter(root_new.handle).state==HOST_POINTER_UNKNOWN,"reused low handle new full root resets");

 reset();activate(root.handle,31);current=&child_owner;
 C(setter(root.handle,31,HOST_POINTER_NATIVE_ROLE)==STATUS_ACCESS_DENIED,
   "foreign caller cannot declare the root itself");
 C(setter(child.handle,0,HOST_POINTER_NATIVE_ROLE)==STATUS_INVALID_PARAMETER,
   "native role declaration requires generation");
 coordinate_hwnd=child.handle;track_index=1;arm(child.handle,TME_LEAVE);
 C(setter(child.handle,32,HOST_POINTER_REGISTER)==0&&getter(root.handle).state==HOST_POINTER_UNSUPPORTED,
   "foreign child independent xdg root declares own HWND, actual structural root becomes unknown");
 current=&owner;outside(root.handle,31);current=&child_owner;update_mouse_tracking_info(child.handle);
 C(!leave_count&&tracks[1].info.dwFlags,"foreign native child transition cannot falsely expire tracking");
 C(setter(child.handle,32,HOST_POINTER_OUTSIDE)==STATUS_ACCESS_DENIED,
   "child cannot set authoritative OUTSIDE");
 current=&owner;activate(root_new.handle,33);current=&child_owner;
 child.parent=&root_new;host_pointer_reparent(&child);
 C(getter(root_new.handle).state==HOST_POINTER_UNSUPPORTED&&getter(root.handle).state==HOST_POINTER_UNSUPPORTED,
   "reparenting retained native child disables new structural root without reviving old one");
 C(setter(child.handle,32,HOST_POINTER_NATIVE_ROLE)==0&&getter(root_new.handle).leave_generation==0,
   "delayed old declaration only conservatively disables actual new root");
 child.parent=&desktop;host_pointer_reparent(&child);setter(child.handle,34,HOST_POINTER_REGISTER);
 C(getter(child.handle).state==HOST_POINTER_UNSUPPORTED,
   "promoted retained child HWND never revives authority from old generation");
 reset();activate(root.handle,35);current=&child_owner;child.is_orphan=true;
 C(setter(child.handle,36,HOST_POINTER_NATIVE_ROLE)==STATUS_ACCESS_DENIED&&getter(root.handle).state==HOST_POINTER_INSIDE,
   "orphan child cannot declare or disable live root");
 current=&owner;root.is_orphan=true;
 C(setter(root.handle,35,HOST_POINTER_REGISTER)==STATUS_ACCESS_DENIED&&!getter(root.handle).root,
   "orphan native top-level cannot register or expose stale focus");
 reset();activate(root.handle,37);current=&child_owner;
 C(setter(child.handle,38,HOST_POINTER_NATIVE_ROLE)==0&&getter(root.handle).state==HOST_POINTER_UNSUPPORTED,
   "foreign native popup/layer/subsurface declaration uses same owner-root gate");
 reset();activate(root.handle,39);setter(popup.handle,40,HOST_POINTER_NATIVE_ROLE);
 C(getter(root.handle).state==HOST_POINTER_INSIDE&&getter(popup.handle).state==HOST_POINTER_UNKNOWN,
   "independent popup declaration does not disable unrelated structural root");

 reset();activate(root.handle,27);activate(popup.handle,28);coordinate_hwnd=popup.handle;arm(popup.handle,TME_LEAVE);
 outside(root.handle,27);update_mouse_tracking_info(popup.handle);
 C(!leave_count&&tracks[0].info.dwFlags&&getter(popup.handle).root==popup.handle,"independent popup is its own root not owner chain");

 reset();activate(root.handle,29);arm(root.handle,TME_LEAVE);setter(root.handle,29,HOST_POINTER_UNKNOWN);update_mouse_tracking_info(root.handle);
 C(!leave_count&&tracks[0].info.dwFlags,"device capability removal unknown not fabricated leave");

 printf("%u exact host-focus source-contract controls PASS\n",checks);return 0;
}
'''
if __name__=="__main__":main()
