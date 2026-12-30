#!/usr/bin/env python3
"""Exercise actual patched driver callbacks with mocked Wayland/server boundaries.
No Wine build, device or GUI. --old confirms the observed stuck-state red path.
"""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

def extract(source, name):
    match = re.search(r"(?m)^(?:static )?(?:BOOL|void) " + name + r"\([^;]*?\)\s*\{", source, re.S)
    assert match, name
    depth = 1
    end = match.end()
    while depth:
        if source[end] == "{": depth += 1
        if source[end] == "}": depth -= 1
        end += 1
    return source[match.start():end]

def main():
    cli=argparse.ArgumentParser()
    cli.add_argument("root",type=Path)
    cli.add_argument("--old",action="store_true")
    a=cli.parse_args()
    source=(a.root/"dlls/winewayland.drv/wayland_pointer.c").read_text()
    window=(a.root/"dlls/winewayland.drv/window.c").read_text()
    surface=(a.root/"dlls/winewayland.drv/wayland_surface.c").read_text()
    if not a.old:
        assert "wayland_pointer_prepare_moveresize(hwnd, button_serial)" in window
        assert "pointer.moveresize_hwnd = NULL;" in surface and "pointer.moveresize_left_up_hwnd = NULL;" in surface
        assert source.count("pointer->moveresize_hwnd = pointer->moveresize_left_up_hwnd = NULL;")==2
    helpers="" if a.old else "\n".join(extract(source,n) for n in
        ("wayland_pointer_prepare_moveresize","pointer_moveresize_button","pointer_moveresize_leave"))
    if a.old:
        assert "wayland_surface_is_toplevel(surface) && button_serial)" in window
        helpers="static BOOL wayland_pointer_prepare_moveresize(HWND hwnd, uint32_t serial) { return !!serial && process_wayland.pointer.focused_hwnd==hwnd && process_wayland.pointer.button_serial==serial; }"
    code=HEADER+helpers+"\n"+extract(source,"pointer_handle_leave")+"\n"+extract(source,"pointer_handle_button")+TEST
    with tempfile.TemporaryDirectory(prefix="wine-moveresize-contract.") as tmp:
        src=Path(tmp)/"test.c"
        exe=Path(tmp)/"test"
        src.write_text(code)
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror","-Wno-unused-parameter","-pthread",str(src),"-o",str(exe)],check=True)
        subprocess.run([str(exe),"old" if a.old else "fixed"],check=True)

HEADER=r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
typedef unsigned int BOOL;
typedef void *HWND;
#define TRUE 1
#define FALSE 0
#define BTN_LEFT 272
#define BTN_RIGHT 273
#define BTN_MIDDLE 274
#define BTN_SIDE 275
#define BTN_EXTRA 276
#define BTN_FORWARD 277
#define BTN_BACK 278
#define WL_POINTER_BUTTON_STATE_PRESSED 1
#define WL_POINTER_BUTTON_STATE_RELEASED 0
#define INPUT_MOUSE 0
#define MOUSEEVENTF_LEFTDOWN 2
#define MOUSEEVENTF_LEFTUP 4
#define MOUSEEVENTF_RIGHTDOWN 8
#define MOUSEEVENTF_RIGHTUP 16
#define MOUSEEVENTF_MIDDLEDOWN 32
#define MOUSEEVENTF_XDOWN 128
#define XBUTTON1 1
#define XBUTTON2 2
#define SEND_HWMSG_RAWINPUT 1
#define TRACE(...) do { if (0) printf(__VA_ARGS__); } while (0)
typedef struct { unsigned type; struct { unsigned dwFlags,mouseData; } mi; } INPUT;
struct wl_pointer { int unused; };
struct wl_surface { HWND hwnd; };
struct wayland_pointer {
    HWND focused_hwnd, popup_serial_hwnd, left_button_hwnd, moveresize_hwnd, moveresize_left_up_hwnd;
    uint32_t enter_serial, button_serial, popup_serial, left_button_serial, moveresize_serial;
    uint64_t popup_serial_time;
    struct {unsigned flags;} frame;
    pthread_mutex_t mutex;
};
static struct { struct wayland_pointer pointer; int input_serial; } process_wayland = {.pointer.mutex=PTHREAD_MUTEX_INITIALIZER};
static unsigned held, left_down, left_up, right_up, other, physical_left, frame_calls;
static HWND last_up_target;
static void InterlockedExchange(int *p,int v){*p=v;}
static HWND wl_surface_get_user_data(struct wl_surface *s){return s->hwnd;}
static HWND wayland_pointer_get_focused_hwnd(void){return process_wayland.pointer.focused_hwnd;}
static unsigned long long wayland_time_ms(void){return 123;}
static void wayland_cancel_layer_menu_if_needed(HWND hwnd){}
static void __attribute__((unused)) pointer_handle_frame(void *data,struct wl_pointer *wl_pointer){frame_calls++;}
static void NtUserSendHardwareInput(HWND hwnd,int flags,const INPUT *i,int unused)
{
    if (flags != SEND_HWMSG_RAWINPUT || i->type != INPUT_MOUSE) abort();
    if (i->mi.dwFlags==MOUSEEVENTF_LEFTDOWN){held|=1;left_down++;}
    else if(i->mi.dwFlags==MOUSEEVENTF_LEFTUP){held&=~1u;left_up++;last_up_target=hwnd;}
    else if(i->mi.dwFlags==MOUSEEVENTF_RIGHTDOWN)held|=2;
    else if(i->mi.dwFlags==MOUSEEVENTF_RIGHTUP){held&=~2u;right_up++;}
    else other++;
}
'''
TEST=r'''
static struct wl_surface first={(HWND)(uintptr_t)0x100}, second={(HWND)(uintptr_t)0x200};
static void reset(void)
{
    struct wayland_pointer *p=&process_wayland.pointer;
    p->focused_hwnd=first.hwnd;
    p->popup_serial_hwnd=p->left_button_hwnd=p->moveresize_hwnd=p->moveresize_left_up_hwnd=NULL;
    p->enter_serial=p->button_serial=p->left_button_serial=p->moveresize_serial=p->popup_serial=0;
    p->popup_serial_time=0; p->frame.flags=0;
    held=left_down=left_up=right_up=other=physical_left=0;last_up_target=NULL;
}
static void button(unsigned code,unsigned down,unsigned serial)
{
    if(code==BTN_LEFT) physical_left=down;
    pointer_handle_button(NULL,NULL,serial,100,code,down);
}
static void leave(struct wl_surface *s){pointer_handle_leave(NULL,NULL,99,s);}
static void enter(struct wl_surface *s){process_wayland.pointer.focused_hwnd=s->hwnd;}
static unsigned failures, count;
static void check(int cond,const char *label,int expected_red,int old)
{
    count++;
    printf("%s %s%s\n",cond?"PASS":"FAIL",label,(old && expected_red)?" (expected old red)":"");
    if(!!cond == !!(old && expected_red)) failures++;
}
#define C(test,label,red) check((test),(label),(red),old)
int main(int argc,char **argv)
{
    int old=argc==2 && !strcmp(argv[1],"old");
    reset(); button(BTN_LEFT,1,11);
    C(wayland_pointer_prepare_moveresize(first.hwnd,11), "exact left request armed",0);
    C(held==1 && left_up==0 && physical_left,"request alone cannot synthesize up",0);
    leave(&first);
    C(held==0 && left_up==1 && physical_left && last_up_target==first.hwnd,
      "matching leave cancels logical left while physical press remains; no reenter needed",1);
    leave(&first);
    C(left_up==1,"repeated leave no extra cancellation",1);
    enter(&first); button(BTN_LEFT,0,12);
    C(left_up==1 && !held && !physical_left,"same ownership native release delivered once in total",0);

    reset(); button(BTN_LEFT,1,21); wayland_pointer_prepare_moveresize(first.hwnd,21);
    button(BTN_LEFT,0,22); leave(&first);
    C(left_up==1 && !held,"ignored request then real up then ordinary leave",0);

    reset(); button(BTN_LEFT,1,31); leave(&first);
    C(left_up==0 && held==1,"ordinary capture/OLE leave has no delegated cancellation",0);

    reset(); button(BTN_LEFT,1,41);
    C(!wayland_pointer_prepare_moveresize(first.hwnd,40),"stale serial rejected",0);
    leave(&first); C(!left_up && held==1,"wrong serial cannot cancel",0);

    reset(); button(BTN_LEFT,1,51);
    C(!wayland_pointer_prepare_moveresize(second.hwnd,51),"wrong HWND rejected",0);
    leave(&first); C(!left_up && held==1,"wrong HWND cannot cancel",0);

    reset(); button(BTN_RIGHT,1,61); wayland_pointer_prepare_moveresize(first.hwnd,61); leave(&first);
    C(!left_up && !right_up && held==2,"non-left request never clears other button",0);

    reset(); button(BTN_RIGHT,1,71); button(BTN_LEFT,1,72); wayland_pointer_prepare_moveresize(first.hwnd,72);
    leave(&first); C(left_up==1 && !right_up && held==2,"chord handoff only releases initiating left",1);
    enter(&first); button(BTN_RIGHT,0,73); button(BTN_LEFT,0,74);
    C(left_up==1 && right_up==1 && !held,"chord native releases correctly independent",0);

    reset(); button(BTN_LEFT,1,81); wayland_pointer_prepare_moveresize(first.hwnd,81); leave(&first);
    enter(&first); button(BTN_LEFT,1,82); button(BTN_LEFT,0,83);
    C(left_down==2 && left_up==2 && !held,"new press after handoff gets its own release",1);

    reset(); button(BTN_LEFT,1,91); wayland_pointer_prepare_moveresize(first.hwnd,91); leave(&first);
    enter(&second); button(BTN_LEFT,0,92);
    C(left_up==2 && last_up_target==second.hwnd,"different HWND release not suppressed",1);

    reset(); button(BTN_LEFT,1,101); wayland_pointer_prepare_moveresize(first.hwnd,101);
    button(BTN_LEFT,1,102); leave(&first);
    C(!left_up && held==1,"new press invalidates ignored pending request",0);

    reset(); button(BTN_LEFT,1,111); wayland_pointer_prepare_moveresize(first.hwnd,111);
    leave(&second);
    C(!left_up && process_wayland.pointer.focused_hwnd==first.hwnd,"stale foreign leave cannot consume pending",1);

    reset(); button(BTN_LEFT,1,121);
    button(0x1ff,1,122);
    C(process_wayland.pointer.button_serial==121 && process_wayland.pointer.popup_serial==121 && !other,
      "unknown native button must not displace valid serial or dispatch zero-event",1);
    if (!old) { wayland_pointer_prepare_moveresize(first.hwnd,121); leave(&first); }
    C(old || (left_up==1 && !held),"known left initiation remains usable after unknown button",0);

    reset(); button(BTN_LEFT,1,131); wayland_pointer_prepare_moveresize(first.hwnd,131);
    /* Ordinary leave before request on another HWND: old generic serial may
     * remain, but it must never authorize a left-button handoff on that HWND. */
    button(BTN_LEFT,0,132);
    button(BTN_LEFT,1,133); leave(&second); enter(&second);
    wayland_pointer_prepare_moveresize(second.hwnd,133); leave(&second);
    C(left_up==1 && held==1,"stale left serial cannot arm different focus",0);

    reset(); button(BTN_LEFT,1,141); leave(&first); enter(&second);
    wayland_pointer_prepare_moveresize(second.hwnd,141); leave(&second);
    C(!left_up && held==1,"ordinary leave invalidates eligibility on another HWND",0);

    C(frame_calls==0,"empty pending frame must not be dispatched during handoff controls",0);
    printf("moveresize callbacks %u controls, unexpected=%u\n",count,failures);
    return failures?1:0;
}
'''
if __name__=="__main__":
    main()
