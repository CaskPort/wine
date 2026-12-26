#!/usr/bin/env python3
"""Extract exact XInput2 functions: prove warning-only repair, no dispatch."""
import pathlib,re,subprocess,sys,tempfile
from pathlib import Path
before,after=(Path(x).read_text() for x in sys.argv[1:])
def extract(src,name):
    start=re.search(r"^(?:static )?(?:BOOL(?: __attribute__\(\(unused\)\))?|void) "+name+r"\(",src,re.M).start()
    brace=src.index("{",start);depth=1;end=brace+1
    while depth:
        depth+=(src[end]=="{")-(src[end]=="}");end+=1
    return src[start:end]
for src in (before,after):
    dispatch=extract(src,"X11DRV_GenericEvent")
    assert not re.search(r"case XI_RawButton(?:Press|Release):",dispatch)
    assert src.count("X11DRV_RawButtonEvent(")==1
assert extract(before,"X11DRV_GenericEvent")==extract(after,"X11DRV_GenericEvent")
assert extract(before,"X11DRV_RawButtonEvent")==extract(after,"X11DRV_RawButtonEvent").replace(" __attribute__((unused))","")
assert extract(before,"x11drv_xinput2_enable")==extract(after,"x11drv_xinput2_enable").replace("    (void)thread_data; /* Keep the accessor but do not enable raw-button dispatch. */\n","")
stub=r"""
#include <string.h>
#include <stddef.h>
typedef int BOOL; typedef unsigned UINT; typedef int Display; typedef unsigned long Window;
typedef struct { unsigned char *mask; int mask_len, deviceid; } XIEventMask;
typedef struct { int detail,time,sourceid,deviceid,evtype; Display *display; } XIRawEvent;
typedef struct { void *data; } XGenericEventCookie;
typedef struct { int x,y; } POINT;
struct raw_mouse { int count; int data[2]; };
typedef struct { unsigned type; struct { unsigned mouseData,dwFlags,time,dwExtraInfo; int dx,dy; } mi; } INPUT;
struct x11drv_thread_data { Display *display; unsigned root_window_users; unsigned char root_mask[8]; XIEventMask root_events; int xinput2_rawinput,xinput2_pointer; };
struct device_map { int deviceid,buttons[32]; };
extern struct device_map *device_mapping,*pointer_mapping;
extern int xinput2_available;
extern const UINT button_up_data[],button_up_flags[],button_down_data[],button_down_flags[];
extern struct x11drv_thread_data *x11drv_thread_data(void);
extern Window DefaultRootWindow(Display *);
extern int pXISelectEvents(Display *,Window,XIEventMask *,int);
extern UINT EVENT_x11_time_to_win32_time(int);
extern void update_device_mapping(Display *,int);
extern void map_raw_event_coords_to_input(XIRawEvent *,INPUT *,BOOL);
extern void NtUserSendHardwareInput(int,int,INPUT *,int);
extern POINT map_raw_event_coords(XIRawEvent *,int *);
extern void send_mouse_input(void *,POINT,UINT,UINT,UINT,struct raw_mouse *);
#define TRACE(...) ((void)0)
#define XIMaskLen(x) 8
#define XISetMask(mask,bit) ((mask)[0]|=1)
#define XI_LASTEVENT 31
#define XIAllMasterDevices 1
#define NB_BUTTONS 32
#define XI_RawButtonRelease 2
#define TRUE 1
#define FALSE 0
#define INPUT_MOUSE 0
#define MOUSEEVENTF_MOVE 1
#define SEND_HWMSG_NO_MSG 2
"""
with tempfile.TemporaryDirectory() as directory:
    d=Path(directory)
    for name,src in (("before",before),("after",after)):
        c=d/(name+".c")
        c.write_text(stub+"\n"+extract(src,"x11drv_xinput2_enable")+"\n"+extract(src,"X11DRV_RawButtonEvent")+"\n")
        proc=subprocess.run(["cc","-std=gnu11","-Wall","-Werror=unused-variable","-Werror=unused-function","-c",str(c),"-o",str(d/(name+".o"))],capture_output=True,text=True)
        if name=="before":
            assert proc.returncode and "unused variable ‘thread_data’" in proc.stderr and "‘X11DRV_RawButtonEvent’ defined but not used" in proc.stderr,proc.stderr
        else:assert proc.returncode==0,proc.stderr
print("Extracted exact function bodies: both unused warnings red→green; disabled switch and raw handler behavior unchanged")
