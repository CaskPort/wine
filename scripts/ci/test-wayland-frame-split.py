#!/usr/bin/env python3
"""Exercise the exact Wayland frame and win32u accumulator bodies, not a runtime claim."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

def body(text, name):
    m = re.search(r"^static [^\n]+\b" + name + r"\([^;]*?\)\n\{", text, re.M)
    if not m: raise ValueError(name)
    start = m.start()
    pos = m.end() - 1
    n = 0
    for i in range(pos, len(text)):
        if text[i] == "{": n += 1
        elif text[i] == "}":
            n -= 1
            if not n: return text[start:i+1]
    raise ValueError(name)

HEAD = r'''
#include <assert.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef int BOOL;
typedef int NTSTATUS;
typedef unsigned UINT;
typedef long LPARAM;
typedef long LONG;
typedef void *HWND;
#define FALSE 0
#define TRUE 1
#define STATUS_SUCCESS 0
#define INPUT_MOUSE 0
#define MOUSEEVENTF_MOVE 1
#define MOUSEEVENTF_LEFTDOWN 2
#define MOUSEEVENTF_LEFTUP 4
#define MOUSEEVENTF_ABSOLUTE 0x8000
#define MOUSEEVENTF_MOVE_NOCOALESCE 0x2000
#define MOUSEEVENTF_WHEEL 0x800
#define MOUSEEVENTF_HWHEEL 0x1000
#define WHEEL_DELTA 120
#define SEND_HWMSG_RAWINPUT 2
#define SEND_HWMSG_NO_MSG 4
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define TRACE(...) ((void)0)
typedef struct { int x,y; } POINT;
typedef struct { int type; struct { int dx,dy; unsigned dwFlags,mouseData; } mi; } INPUT;
struct raw_mouse { unsigned count; POINT data[64]; };
struct user_thread_info { INPUT mouse_motion; HWND mouse_hwnd; struct raw_mouse raw_mouse; };
static struct user_thread_info info;
static struct user_thread_info *get_user_thread_info(void){return &info;}
static BOOL is_clipped_motion(INPUT_UNUSED);
'''
HEAD = HEAD.replace("static BOOL is_clipped_motion(INPUT_UNUSED);","typedef __typeof__(((INPUT *)0)->mi) MOUSEINPUT;\nstatic BOOL is_clipped_motion(MOUSEINPUT mi) { (void)mi; return FALSE; }")
TAIL1 = r'''
struct wl_pointer;
struct wayland_pointer { void *zwp_locked_pointer_v1; struct wayland_pointer_frame frame; };
static struct {struct wayland_pointer pointer;} process_wayland;
static HWND wayland_pointer_get_focused_hwnd(void){return (HWND)1;}
static int x,y,nraw,nlegacy,nwheel,nbutton;
static struct {int x,y; unsigned flags;} rawseen[64];
static NTSTATUS server_send_hardware_message(HWND hwnd,UINT flags,const INPUT *in,LPARAM arg){
    (void)hwnd;
    const struct raw_mouse *raw = (const struct raw_mouse *)arg;
    unsigned f = in->mi.dwFlags;
    int nx=x,ny=y;
    if(f&MOUSEEVENTF_MOVE){
        if(f&MOUSEEVENTF_ABSOLUTE){nx=in->mi.dx;ny=in->mi.dy;}
        else{nx+=in->mi.dx;ny+=in->mi.dy;}
    }
    for(unsigned i=0;i<(raw->count?raw->count:1);++i){
        int rx=(flags&SEND_HWMSG_RAWINPUT)?(raw->count?raw->data[i].x:0):nx-x;
        int ry=(flags&SEND_HWMSG_RAWINPUT)?(raw->count?raw->data[i].y:0):ny-y;
        if(rx||ry){assert(nraw<64); rawseen[nraw++]=(__typeof__(*rawseen)){rx,ry,f&MOUSEEVENTF_ABSOLUTE};}
    }
    if(flags&SEND_HWMSG_NO_MSG)return 0;
    nlegacy+=(nx!=x||ny!=y);x=nx;y=ny;
    nwheel+=!!(f&(MOUSEEVENTF_WHEEL|MOUSEEVENTF_HWHEEL));
    nbutton+=!!(f&(MOUSEEVENTF_LEFTDOWN|MOUSEEVENTF_LEFTUP));
    return 0;
}
'''
TAIL2 = r'''
static NTSTATUS NtUserSendHardwareInput(HWND hwnd,UINT flags,const INPUT *in,LPARAM p){
    static const struct raw_mouse empty={0};
    return accum_mouse_motion(hwnd,flags,*in,p?(const struct raw_mouse *)p:&empty);
}
'''
CASES = r'''
static void reset(void){memset(&info,0,sizeof(info));memset(&process_wayland,0,sizeof(process_wayland));x=538;y=325;nraw=nlegacy=nwheel=nbutton=0;}
static void frame(int lock,unsigned flags,int ax,int ay,double dx,double dy,double rx,double ry,int wheel){
    struct wayland_pointer_frame *f=&process_wayland.pointer.frame;
    process_wayland.pointer.zwp_locked_pointer_v1=lock?(void*)1:NULL;
    f->flags=flags;f->x=ax;f->y=ay;
    f->dx+=dx;f->dy+=dy;f->dx_raw+=rx;f->dy_raw+=ry;f->scroll=wheel;
    pointer_handle_frame(NULL,NULL);
}
#define A WAYLAND_POINTER_FRAME_ABSOLUTE
#define R WAYLAND_POINTER_FRAME_RELATIVE
#define W WAYLAND_POINTER_FRAME_DISCRETE_WHEEL
#define CHECK(c) do{if(!(c)){fprintf(stderr,"FAIL %s x=%d y=%d raw=%d legacy=%d wheel=%d button=%d\n",#c,x,y,nraw,nlegacy,nwheel,nbutton);return 1;}}while(0)
int main(int argc,char **argv){
    if(argc!=2)return 2;
    reset();
    switch(atoi(argv[1])){
    case 0: frame(0,A|R,648,325,110,0,110,0,0);
        CHECK(x==648&&y==325&&nlegacy==1&&nraw==1&&rawseen[0].x==110&&!rawseen[0].flags);break;
    case 1: frame(0,A|R,507,325,-31,0,-31,0,0);
        CHECK(x==507&&nraw==1&&rawseen[0].x==-31&&!rawseen[0].flags);break;
    case 2: frame(0,R,0,0,20,3,19,2,0);
        CHECK(x==538&&y==325&&!nlegacy&&nraw==1&&rawseen[0].x==19&&rawseen[0].y==2&&!rawseen[0].flags);break;
    case 3: frame(1,R,0,0,20,3,19,2,0);
        CHECK(x==558&&y==328&&nlegacy==1&&nraw==1&&rawseen[0].x==19&&!rawseen[0].flags);break;
    case 4: frame(0,A,648,325,0,0,0,0,0);
        CHECK(x==648&&nlegacy==1&&!nraw);break;
    case 5: frame(0,A|R|W,648,325,110,0,110,0,120);
        CHECK(x==648&&nlegacy==1&&nraw==1&&nwheel==1&&rawseen[0].x==110&&!rawseen[0].flags);break;
    case 6: frame(0,R,0,0,.4,.4,.4,.4,0);
        frame(1,R,0,0,.4,.4,.4,.4,0);
        CHECK(x==538&&y==325&&nraw==1&&rawseen[0].x==1&&rawseen[0].y==1);break;
    case 7: frame(0,A|R,648,325,110,0,110,0,0);
        {INPUT in={.type=INPUT_MOUSE,.mi.dwFlags=MOUSEEVENTF_LEFTDOWN};
         NtUserSendHardwareInput((HWND)1,SEND_HWMSG_RAWINPUT,&in,0);
         in.mi.dwFlags=MOUSEEVENTF_LEFTUP;
         NtUserSendHardwareInput((HWND)1,SEND_HWMSG_RAWINPUT,&in,0);}
        CHECK(x==648&&nbutton==2&&nraw==1&&nlegacy==1);break;
    case 8: frame(1,R|A,648,325,110,0,110,0,0);
        CHECK(x==648&&nraw==1&&!rawseen[0].flags&&nlegacy==1);break;
    case 9: frame(0,A|R,648,325,110,0,110,0,0);
        frame(0,A|R,617,325,-31,0,-31,0,0);
        CHECK(x==617&&nraw==2&&rawseen[0].x==110&&rawseen[1].x==-31&&nlegacy==2);break;
    case 10: frame(0,R,0,0,.4,.4,.4,.4,0);
        frame(0,R,0,0,.4,.4,.4,.4,0);
        CHECK(x==538&&nraw==1&&rawseen[0].x==1&&rawseen[0].y==1&&!nlegacy);break;
    default:return 2;
    }
    printf("PASS %s\n",argv[1]);return 0;
}
'''
def source(root, old=False):
    way=(root/"dlls/winewayland.drv/wayland_pointer.c").read_text()
    inp=(root/"dlls/win32u/input.c").read_text()
    hdr=(root/"dlls/winewayland.drv/waylanddrv.h").read_text()
    decl=hdr[hdr.index("enum wayland_pointer_frame_flags\n{"):hdr.index("struct wayland_pointer\n{")]
    frame=body(way,"pointer_handle_frame")
    if old:
        # Exact historical body is supplied independently by the caller.
        raise ValueError("use separate old tree")
    return HEAD+decl+TAIL1+body(inp,"send_mouse_motion")+"\n"+body(inp,"accum_mouse_motion")+"\n"+TAIL2+frame+"\n"+CASES

def main():
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path);p.add_argument("--old",action="store_true")
    p.add_argument("--print-source",action="store_true");a=p.parse_args()
    s=source(a.root)
    if a.print_source: print(s);return
    with tempfile.TemporaryDirectory() as d:
        out=Path(d)/"probe"
        subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-Wno-unused-parameter","-x","c","-","-lm","-o",str(out)],input=s,text=True,check=True)
        expected_fail={0,1,2,5,6,7,8,9,10} if a.old else set()
        for i in range(11):
            r=subprocess.run([str(out),str(i)],check=False)
            assert r.returncode==int(i in expected_fail),(i,r.returncode,expected_fail)
        print("EXACT_FRAME_AND_ACCUMULATOR_SOURCE_CONTROLS_PASS", "historical-red" if a.old else "fixed-green")
if __name__=="__main__": main()
