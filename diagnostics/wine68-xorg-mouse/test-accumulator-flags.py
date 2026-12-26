#!/usr/bin/env python3
"""Actual win32u accumulator and mouse raw format boundary; diagnostic experiment only."""
import hashlib,re,subprocess,tempfile,sys,pathlib
source=pathlib.Path(sys.argv[1])
pins={'dlls/win32u/input.c':'5d2452a5171d42149d6c3cc63fcd16d63a746a216a741092f2cd08ba0381c093',
      'dlls/winex11.drv/event.c':'82eb7191b58baebcb669526d5af4bfe3ba70e7af373f2ef3d9cabda6093715e8',
      'dlls/winex11.drv/mouse.c':'b1cdf7bcca5345bace9a7ffd0aa64f8f9d9a7af960e5ec7c1acc852ac3b83053',
      'server/queue.c':'f26b438d8ea879b7a0f2014bcdeed8321b320871f5b65bde70bbb920a96fb2b9'}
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
mouse=texts['dlls/winex11.drv/mouse.c'];event=texts['dlls/winex11.drv/event.c'];server=texts['server/queue.c'];client=texts['dlls/win32u/input.c']
assert 'NtUserSendHardwareInput( 0, SEND_HWMSG_NO_MSG, &input, 0 );' in extract(mouse,'X11DRV_RawMotion')
assert 'NtUserSendHardwareInput( NULL, SEND_HWMSG_RAWINPUT, &input, 0 ); /* flush win32u accumulated motion */' in event
assert 'raw_x = rawinput ? raw[i].x : x - desktop_shm->cursor.x;' in extract(server,'queue_mouse_message')
assert 'return x || y || rawmouse->usButtonFlags;' in extract(server,'rawmouse_init')
a=extract(client,'send_mouse_motion');b=extract(client,'accum_mouse_motion')
candidate_a=a.replace('send_mouse_motion( UINT flags )','send_mouse_motion( void )').replace('info->mouse_hwnd, flags,','info->mouse_hwnd, info->mouse_flags,').replace('info->mouse_hwnd = NULL;','info->mouse_hwnd = NULL;\n    info->mouse_flags = 0;')
candidate_b=b.replace('send_mouse_motion( flags )','send_mouse_motion()').replace('info->mouse_hwnd != hwnd ||','info->mouse_hwnd != hwnd || info->mouse_flags != flags ||').replace('info->mouse_hwnd = hwnd;','info->mouse_hwnd = hwnd;\n    info->mouse_flags = flags;')
# Simulation of a flag-retaining accumulator experiment only. Not a product patch:
# it may expose duplicate desktop/client WM_INPUT delivery until dedup is resolved.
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
#define MOUSEEVENTF_MOVE 1
#define MOUSEEVENTF_ABSOLUTE 0x8000
#define MOUSEEVENTF_MOVE_NOCOALESCE 0x2000
#define MOUSEEVENTF_LEFTDOWN 2
#define SEND_HWMSG_RAWINPUT 2
#define SEND_HWMSG_NO_MSG 4
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define TRACE(...) ((void)0)
static BOOL is_clipped_motion(MOUSEINPUT mi){(void)mi;return 0;}
struct row { HWND hwnd; UINT flags; INPUT input; struct raw_mouse raw; };
static struct row rows[10];static size_t nrows;
static NTSTATUS server_send_hardware_message(HWND hwnd, UINT flags,const INPUT *input,LPARAM raw){
    assert(nrows<ARRAY_SIZE(rows));rows[nrows++]=(struct row){hwnd,flags,*input,*(struct raw_mouse*)raw};return 0;
}
'''
post=r'''
#define MOVE(x,y) ((INPUT){.mi={.dx=x,.dy=y,.dwFlags=MOUSEEVENTF_MOVE}})
#define ABS(x,y) ((INPUT){.mi={.dx=x,.dy=y,.dwFlags=MOUSEEVENTF_MOVE|MOUSEEVENTF_ABSOLUTE}})
#define FLUSH ((INPUT){.mi={.dwFlags=MOUSEEVENTF_MOVE_NOCOALESCE}})
static const struct raw_mouse empty_raw={0}, raw={1,{{23,11}}};
static void reset(void){memset(&ti,0,sizeof(ti));nrows=0;}
static void feed(HWND h,UINT f,INPUT i,const struct raw_mouse *r){assert(accum_mouse_motion(h,f,i,r)==0);}
static int raw_x(struct row r){return r.flags&SEND_HWMSG_RAWINPUT?r.raw.data[0].x:r.input.mi.dx;}
static int raw_y(struct row r){return r.flags&SEND_HWMSG_RAWINPUT?r.raw.data[0].y:r.input.mi.dy;}
#define CHECK(name,expr) do {int success=!!(expr);printf("%s %s\n",#name,success?"PASS":"FAIL");if(!success)failed++;}while(0)
int main(void){
    int failed=0;HWND w=(HWND)1,w2=(HWND)2;
    reset();feed(NULL,4,MOVE(23,11),&empty_raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(desktop_signed_flags,nrows==1&&rows[0].flags==4&&raw_x(rows[0])==23&&raw_y(rows[0])==11);
    reset();feed(NULL,4,MOVE(-19,13),&empty_raw);feed(NULL,4,MOVE(7,-21),&empty_raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(desktop_accumulation,nrows==1&&rows[0].flags==4&&raw_x(rows[0])==-12&&raw_y(rows[0])==-8);
    reset();feed(NULL,4,MOVE(23,11),&empty_raw);feed(NULL,2,ABS(300,200),&raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(different_flags_same_hwnd,nrows==2&&rows[0].flags==4&&rows[1].flags==2&&raw_x(rows[0])==23&&raw_x(rows[1])==23);
    reset();feed(w,2,ABS(300,200),&raw);feed(w2,4,MOVE(7,-21),&empty_raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(different_flags_different_hwnd,nrows==2&&rows[0].hwnd==w&&rows[0].flags==2&&rows[1].hwnd==w2&&rows[1].flags==4);
    reset();feed(w,2,ABS(300,200),&raw);feed(w,2,FLUSH,&empty_raw);
    CHECK(core_raw_control,nrows==1&&rows[0].flags==2&&raw_x(rows[0])==23&&raw_y(rows[0])==11);
    reset();feed(w,2,MOVE(5,4),&raw);feed(w,2,MOVE(6,7),&raw);feed(NULL,2,FLUSH,&empty_raw);
    CHECK(core_accumulation_control,nrows==1&&rows[0].raw.count==2&&rows[0].input.mi.dx==11);
    reset();feed(w,2,FLUSH,&empty_raw);CHECK(empty_flush_control,nrows==0);
    reset();feed(w,2,(INPUT){.mi={.dwFlags=MOUSEEVENTF_LEFTDOWN}},&empty_raw);
    CHECK(button_control,nrows==1&&rows[0].input.mi.dwFlags==MOUSEEVENTF_LEFTDOWN);
    return failed?1:0;
}
'''
with tempfile.TemporaryDirectory(prefix='wine-x11-wire-source-') as d:
    for label,x,y,want in [('old',a,b,1),('experimental_flags',candidate_a,candidate_b,0)]:
        data=pre+x+'\n'+y+'\n'+post
        exe=pathlib.Path(d)/label
        subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-x','c','-o',str(exe),'-'],input=data,text=True,check=True)
        p=subprocess.run([str(exe)],text=True,capture_output=True)
        print(label,p.stdout,sep='\n',end='')
        assert p.returncode==want,p.stderr
        rows=p.stdout.splitlines()
        assert len(rows)==8
        if label=='old':assert [r.split()[1] for r in rows]==['FAIL']*4+['PASS']*4,rows
        else:assert all(r.endswith(' PASS') for r in rows),rows
print('X11_ACCUMULATOR_FLAG_LOSS_EXPERIMENT_8_CONTROLS')
