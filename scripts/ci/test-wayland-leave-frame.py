#!/usr/bin/env python3
"""Exact frame accumulator + real leave callback with mock server boundary."""
from pathlib import Path
import argparse
import runpy
import subprocess
import tempfile

def main():
    p=argparse.ArgumentParser()
    p.add_argument("root",type=Path)
    p.add_argument("--old",action="store_true")
    p.add_argument("--print-source",action="store_true")
    a=p.parse_args()
    base=runpy.run_path(str(Path(__file__).with_name("test-wayland-frame-split.py")))
    body=base["body"]
    way=(a.root/"dlls/winewayland.drv/wayland_pointer.c").read_text()
    inp=(a.root/"dlls/win32u/input.c").read_text()
    hdr=(a.root/"dlls/winewayland.drv/waylanddrv.h").read_text()
    decl=hdr[hdr.index("enum wayland_pointer_frame_flags\n{"):hdr.index("struct wayland_pointer\n{")]
    tail=base["TAIL1"].replace(
        "struct wayland_pointer { void *zwp_locked_pointer_v1; struct wayland_pointer_frame frame; };",
        POINTER).replace(
        "struct {struct wayland_pointer pointer;} process_wayland;",
        "struct {struct wayland_pointer pointer; int input_serial;} process_wayland={.pointer.mutex=PTHREAD_MUTEX_INITIALIZER};").replace(
        "return (HWND)1;","return process_wayland.pointer.focused_hwnd;")
    code=base["HEAD"]+"\n#include <pthread.h>\n"+decl+tail+body(inp,"send_mouse_motion")+"\n"+body(inp,"accum_mouse_motion")+"\n"+base["TAIL2"]+body(way,"pointer_handle_frame")+"\n"+STUB+body(way,"pointer_moveresize_leave")+"\n"+body(way,"pointer_handle_leave")+"\n"+CASES
    if a.print_source: print(code); return
    with tempfile.TemporaryDirectory() as tmp:
        exe=Path(tmp)/"probe"
        subprocess.run(["cc","-std=gnu11","-Wall","-Wextra","-Werror","-Wno-unused-parameter","-pthread","-x","c","-","-lm","-o",str(exe)],input=code,text=True,check=True)
        expected_fail={0,1,2,3,7,8,9,10} if a.old else set()
        for i in range(11):
            run=subprocess.run([str(exe),str(i)],check=False)
            assert run.returncode==int(i in expected_fail),(i,run.returncode,expected_fail)
        print("EXACT_LEAVE_FRAME_CONTROLS", "historical-red" if a.old else "fixed-green", "11/11 as expected")
POINTER=r'''
struct wayland_pointer {
    void *zwp_locked_pointer_v1;
    struct wayland_pointer_frame frame;
    HWND focused_hwnd, popup_serial_hwnd, left_button_hwnd, moveresize_hwnd, moveresize_left_up_hwnd;
    uint32_t enter_serial, button_serial, popup_serial, left_button_serial, moveresize_serial;
    uint64_t popup_serial_time;
    pthread_mutex_t mutex;
};
'''
STUB=r'''
struct wl_surface {HWND hwnd;};
static HWND wl_surface_get_user_data(struct wl_surface *s){return s->hwnd;}
static void InterlockedExchange(int *p,int v){*p=v;}
'''
CASES=r'''
static struct wl_surface first={(HWND)1}, second={(HWND)2};
static void reset(void)
{
    struct wayland_pointer *p=&process_wayland.pointer;
    memset(&info,0,sizeof(info)); memset(&p->frame,0,sizeof(p->frame));
    p->focused_hwnd=first.hwnd;
    p->popup_serial_hwnd=p->left_button_hwnd=p->moveresize_hwnd=p->moveresize_left_up_hwnd=NULL;
    p->button_serial=p->popup_serial=p->moveresize_serial=p->left_button_serial=p->enter_serial=0;
    p->zwp_locked_pointer_v1=NULL;
    x=538;y=325;nraw=nlegacy=nwheel=nbutton=0;
}
#define A WAYLAND_POINTER_FRAME_ABSOLUTE
#define R WAYLAND_POINTER_FRAME_RELATIVE
#define W WAYLAND_POINTER_FRAME_DISCRETE_WHEEL
#define CHECK(c) do{if(!(c)){fprintf(stderr,"FAIL %s x=%d y=%d raw=%d legacy=%d wheel=%d button=%d\n",#c,x,y,nraw,nlegacy,nwheel,nbutton);return 1;}}while(0)
static void stage(int lock,unsigned flags,int ax,int ay,double dx,double dy,double rx,double ry,int wheel)
{
    struct wayland_pointer_frame *f=&process_wayland.pointer.frame;
    process_wayland.pointer.zwp_locked_pointer_v1=lock?(void*)1:NULL;
    f->flags=flags;f->x=ax;f->y=ay;f->dx+=dx;f->dy+=dy;
    f->dx_raw+=rx;f->dy_raw+=ry;f->scroll=wheel;
}
static void leave(struct wl_surface *s){pointer_handle_leave(NULL,NULL,99,s);pointer_handle_frame(NULL,NULL);}
int main(int argc,char **argv)
{
    if(argc!=2)return 2;
    reset();
    switch(atoi(argv[1])){
    case 0: stage(0,R,0,0,-210,0,-210,0,0);leave(&first);
        CHECK(x==538&&y==325&&!nlegacy&&nraw==1&&rawseen[0].x==-210&&!rawseen[0].flags&&!nbutton);break;
    case 1: stage(0,A|R,648,325,110,0,110,0,0);leave(&first);
        CHECK(x==648&&y==325&&nlegacy==1&&nraw==1&&rawseen[0].x==110&&!rawseen[0].flags);break;
    case 2: stage(0,R|W,0,0,-210,0,-210,0,120);leave(&first);
        CHECK(x==538&&!nlegacy&&nraw==1&&nwheel==1&&!nbutton);break;
    case 3: stage(0,A,648,325,0,0,0,0,0);leave(&first);
        CHECK(x==648&&nlegacy==1&&!nraw);break;
    case 4: stage(0,R,0,0,.4,.4,.4,.4,0);leave(&first);
        CHECK(x==538&&!nraw&&!nlegacy&&!nbutton);break;
    case 5: stage(0,R,0,0,-210,0,-210,0,0);
        pointer_handle_leave(NULL,NULL,99,&second);
        CHECK(process_wayland.pointer.focused_hwnd==first.hwnd&&!nraw&&!nlegacy);break;
    case 6: process_wayland.pointer.left_button_serial=11;
        process_wayland.pointer.left_button_hwnd=first.hwnd;
        leave(&first); CHECK(!nraw&&!nlegacy&&!nbutton);break;
    case 7: stage(1,R,0,0,20,3,19,2,0);leave(&first);
        CHECK(x==558&&y==328&&nlegacy==1&&nraw==1&&rawseen[0].x==19);break;
    case 8: stage(0,R,0,0,-210,0,-210,0,0);leave(&first);
        memset(&process_wayland.pointer.frame,0,sizeof(process_wayland.pointer.frame));
        process_wayland.pointer.focused_hwnd=second.hwnd;
        stage(0,A|R,648,325,110,0,110,0,0);pointer_handle_frame(NULL,NULL);
        CHECK(x==648&&nlegacy==1&&nraw==2&&rawseen[0].x==-210&&rawseen[1].x==110);break;
    case 9: stage(0,R,0,0,-210,0,-210,0,0);leave(&first);leave(&first);
        CHECK(nraw==1&&!nlegacy&&!nbutton);break;
    case 10: stage(0,W,0,0,0,0,0,0,120);leave(&first);
        CHECK(nwheel==1&&!nraw&&!nlegacy&&!nbutton);break;
    default:return 2;
    }
    printf("PASS %s\n",argv[1]);return 0;
}
'''
if __name__=="__main__": main()
