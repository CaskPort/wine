#!/usr/bin/env python3
"""Exact before/after extracted implementation tests. No native runtime claim."""
import hashlib,re,subprocess,tempfile,sys,pathlib
source=pathlib.Path(sys.argv[1]);mode=sys.argv[2];assert mode in ('old','fixed')
pins={"old":{"dlls/win32u/input.c":"5d2452a5171d42149d6c3cc63fcd16d63a746a216a741092f2cd08ba0381c093","dlls/win32u/ntuser_private.h":"514798fd250356fab6ac2f89dc128555d5525ee782d52dd30150a453c8c7275a","dlls/winex11.drv/mouse.c":"b1cdf7bcca5345bace9a7ffd0aa64f8f9d9a7af960e5ec7c1acc852ac3b83053"},"fixed":{"dlls/win32u/input.c":"673697f40c9e98524419cb30a646b13d0c05ad455b220db1c17f5c2ed17b5ddb","dlls/win32u/ntuser_private.h":"0d097ae31fa61a8938d71e66ef1322a8cc11062d861952f6da8632b17bd573cf","dlls/winex11.drv/mouse.c":"e7c4415c6ba167f12f1ecc9c076aae03c01de75d81e3cf5944d5060c5c8b91ce"}}[mode]
texts={}
for p,want in pins.items():
    data=(source/p).read_bytes();assert hashlib.sha256(data).hexdigest()==want,p
    texts[p]=data.decode()
def extract(text,name):
    start=re.search(r'(?m)^static [^\n]*\b'+name+r'\(',text).start()
    brace=text.index('{',start);depth=1;end=brace+1
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[start:end]
mouse=texts['dlls/winex11.drv/mouse.c'];client=texts['dlls/win32u/input.c'];header=texts['dlls/win32u/ntuser_private.h']
assert ('UINT                          mouse_flags;' in header)==(mode=='fixed')
a=extract(client,'send_mouse_motion');b=extract(client,'accum_mouse_motion');c=extract(mouse,'X11DRV_RawMotion')
pre=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stddef.h>
typedef unsigned int UINT;
typedef int BOOL, NTSTATUS;
typedef intptr_t LPARAM;
typedef void *HWND;
typedef struct {int x,y;} POINT;
typedef struct {int dx,dy; UINT mouseData,dwFlags,time,dwExtraInfo;} MOUSEINPUT;
typedef struct {UINT type; MOUSEINPUT mi;} INPUT;
struct raw_mouse {UINT count;POINT data[64];};
struct user_thread_info {struct raw_mouse raw_mouse; INPUT mouse_motion; HWND mouse_hwnd; UINT mouse_flags;};
static struct user_thread_info ti;
static struct user_thread_info *get_user_thread_info(void){return &ti;}
#define STATUS_SUCCESS 0
#define MOUSEEVENTF_VIRTUALDESK 0x4000
#define FALSE 0
#define TRUE 1
#define INPUT_MOUSE 0
#define MOUSEEVENTF_MOVE 1
#define MOUSEEVENTF_ABSOLUTE 0x8000
#define MOUSEEVENTF_MOVE_NOCOALESCE 0x2000
#define MOUSEEVENTF_LEFTDOWN 2
#define SEND_HWMSG_RAWINPUT 2
#define SEND_HWMSG_NO_MSG 4
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define TRACE(...) ((void)0)
static BOOL clipped;
static BOOL is_clipped_motion(MOUSEINPUT mi){(void)mi;return clipped;}
struct row { HWND hwnd; UINT flags; INPUT input; struct raw_mouse raw; };
static struct row rows[10];static size_t nrows;
static NTSTATUS server_send_hardware_message(HWND hwnd, UINT flags,const INPUT *input,LPARAM raw){
    assert(nrows<ARRAY_SIZE(rows));rows[nrows++]=(struct row){hwnd,flags,*input,*(struct raw_mouse*)raw};return 0;
}
'''

backend=r'''
typedef struct {unsigned long serial;void *data;} XGenericEventCookie;
typedef struct {UINT time;} XIRawEvent;
struct x11drv_thread_data {int xinput2_rawinput;};
static struct x11drv_thread_data td;
static BOOL broken_rawevents,old_serial,map_ok;static UINT map_flags;static POINT map_pt;
static struct x11drv_thread_data *x11drv_thread_data(void){return &td;}
static UINT EVENT_x11_time_to_win32_time(UINT time){return time;}
static BOOL is_old_motion_event(unsigned long serial){(void)serial;return old_serial;}
static BOOL map_raw_event_coords_to_input(XIRawEvent *e,INPUT *i,BOOL raw){
    (void)e;assert(raw);i->mi.dwFlags=map_flags;i->mi.dx=map_pt.x;i->mi.dy=map_pt.y;return map_ok;
}
static POINT map_raw_event_coords(XIRawEvent *e,POINT *raw){(void)e;*raw=map_pt;return map_pt;}
static void send_mouse_input(HWND hwnd,POINT pt,UINT flags,UINT data,UINT time,struct raw_mouse *raw){
    INPUT i={.mi={.dx=pt.x,.dy=pt.y,.dwFlags=flags|MOUSEEVENTF_MOVE,.mouseData=data,.time=time}};
    accum_mouse_motion(hwnd,SEND_HWMSG_RAWINPUT,i,raw);
}
static void NtUserSendHardwareInput(HWND hwnd,UINT flags,INPUT *i,LPARAM param){
    const struct raw_mouse zero={0};accum_mouse_motion(hwnd,flags,*i,param?(void*)param:&zero);
}
'''
post=r'''
#define MOVE(x,y) ((INPUT){.mi={.dx=x,.dy=y,.dwFlags=MOUSEEVENTF_MOVE}})
#define ABS(x,y) ((INPUT){.mi={.dx=x,.dy=y,.dwFlags=MOUSEEVENTF_MOVE|MOUSEEVENTF_ABSOLUTE}})
#define FLUSH ((INPUT){.mi={.dwFlags=MOUSEEVENTF_MOVE_NOCOALESCE}})
static const struct raw_mouse empty_raw={0}, raw={1,{{23,11}}};
static void reset(void){memset(&ti,0,sizeof(ti));nrows=0;clipped=broken_rawevents=old_serial=0;map_ok=1;map_flags=MOUSEEVENTF_MOVE;map_pt=(POINT){23,11};td.xinput2_rawinput=1;}
static void feed(HWND h,UINT f,INPUT i,const struct raw_mouse *r){assert(accum_mouse_motion(h,f,i,r)==0);}
static int raw_x(struct row r){return r.flags&SEND_HWMSG_RAWINPUT?(r.raw.count?r.raw.data[0].x:0):r.input.mi.dx;}
static int raw_y(struct row r){return r.flags&SEND_HWMSG_RAWINPUT?(r.raw.count?r.raw.data[0].y:0):r.input.mi.dy;}
static BOOL event(void){XIRawEvent e={7};XGenericEventCookie c={1,&e};return X11DRV_RawMotion(&c);}
#define CHECK(name,expr) do {int success=!!(expr);printf("%s %s\n",#name,success?"PASS":"FAIL");if(!success)failed++;}while(0)
int main(void){
    int failed=0;HWND w=(HWND)1,w2=(HWND)2;
    reset();feed(NULL,4,MOVE(23,11),&empty_raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(raw_only_signed_flags,nrows==1&&rows[0].flags==4&&raw_x(rows[0])==23&&raw_y(rows[0])==11);
    reset();feed(NULL,4,MOVE(-19,13),&empty_raw);feed(NULL,4,MOVE(7,-21),&empty_raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(raw_only_samples_distinct,nrows==2&&raw_x(rows[0])==-19&&raw_y(rows[0])==13&&raw_x(rows[1])==7&&raw_y(rows[1])==-21&&rows[0].flags==4&&rows[1].flags==4);
    reset();feed(NULL,4,MOVE(23,11),&empty_raw);feed(NULL,2,ABS(300,200),&raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(different_flags_same_hwnd,nrows==2&&rows[0].flags==4&&rows[1].flags==2&&raw_x(rows[0])==23&&raw_x(rows[1])==23);
    reset();feed(w,2,ABS(300,200),&raw);feed(w2,4,MOVE(7,-21),&empty_raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(different_flags_different_hwnd,nrows==2&&rows[0].hwnd==w&&rows[0].flags==2&&rows[1].hwnd==w2&&rows[1].flags==4);
    reset();feed(w,2,ABS(300,200),&raw);feed(w,0,(INPUT){.mi={.dwFlags=MOUSEEVENTF_LEFTDOWN}},&empty_raw);
    CHECK(button_flush_preserves_prior_flags,nrows==2&&rows[0].flags==2&&rows[1].flags==0);
    reset();feed(w,2,ABS(300,200),&raw);feed(w,2,FLUSH,&empty_raw);
    CHECK(core_raw_control,nrows==1&&rows[0].flags==2&&raw_x(rows[0])==23&&raw_y(rows[0])==11);
    reset();feed(w,2,MOVE(5,4),&raw);feed(w,2,MOVE(6,7),&raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(core_accumulation_control,nrows==1&&rows[0].raw.count==2&&rows[0].input.mi.dx==11);
    reset();feed(w,2,FLUSH,&empty_raw);CHECK(empty_flush_control,nrows==0);
    reset();feed(w,2,(INPUT){.mi={.dwFlags=MOUSEEVENTF_LEFTDOWN}},&empty_raw);
    CHECK(button_control,nrows==1&&rows[0].input.mi.dwFlags==MOUSEEVENTF_LEFTDOWN);
    reset();feed(w,6,(INPUT){.mi={.dwFlags=MOUSEEVENTF_MOVE|MOUSEEVENTF_MOVE_NOCOALESCE}},&raw);feed(w,2,ABS(300,200),&empty_raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(wayland_raw_then_legacy,nrows==2&&rows[0].flags==6&&raw_x(rows[0])==23&&rows[0].input.mi.dx==0&&rows[1].flags==2&&rows[1].raw.count==0);
    reset();feed(w,2,ABS(300,200),&raw);clipped=1;feed(w,2,ABS(301,201),&raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(clipping_control,nrows==2&&rows[0].flags==2&&rows[1].flags==2);
    reset();struct raw_mouse full={64,{{1,2}}};feed(w,2,MOVE(1,2),&full);feed(w,2,MOVE(3,4),&raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(capacity_control,nrows==2&&rows[0].raw.count==64&&rows[1].raw.count==1);
    reset();BOOL ret=event();feed(NULL,2,FLUSH,&empty_raw);
    CHECK(desktop_relative_no_replay,ret&&nrows==0);
    reset();map_flags|=MOUSEEVENTF_ABSOLUTE|MOUSEEVENTF_VIRTUALDESK;ret=event();feed(NULL,2,FLUSH,&empty_raw);
    CHECK(desktop_absolute_unchanged,ret&&nrows==1&&rows[0].flags==4&&(rows[0].input.mi.dwFlags&MOUSEEVENTF_ABSOLUTE));
    reset();td.xinput2_rawinput=0;ret=event();feed(NULL,2,FLUSH,&empty_raw);
    CHECK(client_relative_unchanged,ret&&nrows==1&&rows[0].flags==2&&raw_x(rows[0])==23);
    reset();map_ok=0;ret=event();feed(NULL,2,FLUSH,&empty_raw);
    CHECK(mapping_failure_control,!ret&&nrows==0);
    reset();map_flags=0;ret=event();feed(NULL,2,FLUSH,&empty_raw);
    CHECK(zero_motion_control,!ret&&nrows==0);
    reset();broken_rawevents=old_serial=1;ret=event();feed(NULL,2,FLUSH,&empty_raw);
    CHECK(stale_serial_control,!ret&&nrows==0);
    return failed?1:0;
}
'''
data=pre+a+'\n'+b+'\n'+backend+'\n'+c+'\n'+post
with tempfile.TemporaryDirectory(prefix='wine-x11-stage1-') as d:
    exe=pathlib.Path(d)/'test'
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-x','c','-o',str(exe),'-'],input=data,text=True,check=True)
    p=subprocess.run([str(exe)],text=True,capture_output=True)
    print(mode,p.stdout,sep='\n',end='')
    assert p.returncode==(1 if mode=='old' else 0),p.stderr
    rows=p.stdout.splitlines();assert len(rows)==18
    expected_red={'raw_only_signed_flags','raw_only_samples_distinct','different_flags_same_hwnd','different_flags_different_hwnd','button_flush_preserves_prior_flags','desktop_relative_no_replay'}
    assert {r.split()[0] for r in rows if r.endswith(' FAIL')}==(expected_red if mode=='old' else set()),rows
print('X11_STAGE1_CONTROL_CONTRACT',mode,'18')
