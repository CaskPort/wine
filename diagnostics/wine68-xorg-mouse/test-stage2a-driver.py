#!/usr/bin/env python3
"""Actual X11 peer selection helpers with deterministic Xlib/server doubles."""
import pathlib,sys,re,subprocess,tempfile,hashlib
p=pathlib.Path(sys.argv[1])
pins={"dlls/winex11.drv/mouse.c":"d191f7f85c328ba0b2b6958644b2f20ccdc3998eae6635b59839df89cfb8c8ed","dlls/winex11.drv/x11drv.h":"7223123fd7e5ce9ad12eeba070529d3d6b8289a46155d3e0d5d9d93e4bd2f69c","dlls/winex11.drv/window.c":"43935d976988bd0d1eb360a07c02773a475711caca0e678a583b2d8fccc99520","dlls/winex11.drv/event.c":"e4354656d73f834de6798002890875924cc35b3ae07de3e6602a65c5b1024908"}
for name,digest in pins.items():assert hashlib.sha256((p/name).read_bytes()).hexdigest()==digest,name
s=(p/'dlls/winex11.drv/mouse.c').read_text()
def extract(name):
 m=re.search(r'(?m)^(?:static )?[^ \t\n/*][^\n]*\b'+name+r'\(',s);assert m,name
 i=s.index('{',m.start());j=i+1;depth=1
 while depth:depth+=(s[j]=='{')-(s[j]=='}');j+=1
 return s[m.start():j]
funcs='\n'.join(map(extract,['x11_raw_peer_reserve','x11_raw_peer_release','x11_raw_xerror','x11_raw_select_checked','x11_raw_mask_checked','x11drv_xinput2_enable','x11drv_xinput2_disable']))
pre=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#define __int64 long long
typedef int BOOL;
typedef struct Display {int value;} Display;
typedef struct XErrorEvent {int value;} XErrorEvent;
typedef unsigned long Window;
typedef struct {int deviceid,mask_len; unsigned char *mask;} XIEventMask;
#define TRUE 1
#define FALSE 0
#define False 0
#define Success 0
#define TRACE(...) ((void)0)
#define XI_LASTEVENT 32
#define XIAllMasterDevices 1
#define XI_RawMotion 17
#define XI_RawButtonPress 15
#define XI_RawButtonRelease 16
#define XI_RawTouchBegin 22
#define XI_RawTouchUpdate 23
#define XI_RawTouchEnd 24
#define XI_TouchBegin 18
#define XI_TouchUpdate 19
#define XI_TouchEnd 20
#define XIMaskLen(n) (((n)>>3)+1)
#define XISetMask(mask,n) ((mask)[(n)>>3]|=(1<<((n)&7)))
#define XIClearMask(mask,n) ((mask)[(n)>>3]&=~(1<<((n)&7)))
#define XIMaskIsSet(mask,n) ((mask)[(n)>>3]&(1<<((n)&7)))
static Display d;
struct x11drv_thread_data {
 Display *display;int root_window_users,xinput2_rawinput,xinput2_major,xinput2_minor;
 unsigned char root_mask[XIMaskLen(XI_LASTEVENT)];XIEventMask root_events;
 unsigned __int64 x11_raw_peer_lease;BOOL x11_raw_root_checked;
};
static struct x11drv_thread_data data;
static struct x11drv_thread_data *x11drv_thread_data(void){return &data;}
static BOOL xinput2_available=TRUE,broken_rawevents=FALSE;
static Window DefaultRootWindow(Display *p){assert(p==&d);return 1;}
static char order[64];static size_t pos;
static void mark(char what){assert(pos+1<sizeof(order));order[pos++]=what;order[pos]=0;}
static unsigned int selection_error,mask_mismatch;static bool selected;
static int mock_select(Display *p,Window w,XIEventMask *mask,int count){
 assert(p==&d&&count==1);mark('S');
 if(w==1&&!selection_error) selected=!!XIMaskIsSet(mask->mask,XI_RawMotion);
 return Success;
}
static XIEventMask *mock_get(Display *p,Window w,int *count){
 assert(p==&d&&w==1);mark('M');
 XIEventMask *m=calloc(1,sizeof(*m)+XIMaskLen(XI_LASTEVENT));assert(m);
 m->deviceid=XIAllMasterDevices;m->mask_len=XIMaskLen(XI_LASTEVENT);m->mask=(unsigned char *)(m+1);
 if (selected||mask_mismatch)XISetMask(m->mask,XI_RawMotion);
 *count=1;return m;
}
static int (*pXISelectEvents)(Display *,Window,XIEventMask *,int)=mock_select;
static XIEventMask *(*pXIGetSelectedEvents)(Display *,Window,int *)=mock_get;
static void X11DRV_expect_error(Display *p,int (*cb)(Display *,XErrorEvent *,void *),void *arg){
 assert(p==&d&&cb&&arg==NULL);mark('E');
}
static void XSync(Display *p,int discard){assert(p==&d&&!discard);mark('Y');}
static int X11DRV_check_error(void){mark('C');return selection_error;}
static void XFree(void *p){free(p);}
struct x11_raw_motion_peer_request {unsigned int reserve;unsigned __int64 lease;};
struct x11_raw_motion_peer_reply {unsigned __int64 lease;unsigned int accepted;};
#define SERVER_START_REQ(n) { struct n##_request a={0},*req=&a;struct n##_reply b={0},*reply=&b;
#define SERVER_END_REQ }
static unsigned __int64 server_lease;static bool reserve_fail;
static int mock_call(struct x11_raw_motion_peer_request *req,struct x11_raw_motion_peer_reply *reply){
 mark(req->reserve?'R':'L');
 if(req->reserve){if(reserve_fail)return 1;server_lease=7;reply->lease=server_lease;reply->accepted=1;}
 else if(req->lease==server_lease&&server_lease){server_lease=0;reply->accepted=1;}
 return 0;
}
#define wine_server_call(req) mock_call(req,reply)
'''
post=r'''
static unsigned tests;
#define T(name,expr) do{assert(expr);puts(#name " PASS");++tests;}while(0)
static void clear_order(void){memset(order,0,sizeof(order));pos=0;}
static void reset(void){memset(&data,0,sizeof(data));data.display=&d;data.root_events=(XIEventMask){XIAllMasterDevices,sizeof(data.root_mask),data.root_mask};data.xinput2_major=2;data.xinput2_minor=2;selection_error=mask_mismatch=0;selected=reserve_fail=false;server_lease=0;broken_rawevents=FALSE;xinput2_available=TRUE;pXIGetSelectedEvents=mock_get;clear_order();}
int main(void){
 reset();x11drv_xinput2_enable(&d,1);
 T(reserve_before_native_select,!strcmp(order,"RS")&&data.x11_raw_peer_lease==7&&selected);
 clear_order();x11drv_xinput2_enable(&d,1);T(nested_no_rereserve,!pos&&data.root_window_users==2);
 x11drv_xinput2_disable(&d,1);T(nested_no_release,!pos&&data.root_window_users==1);
 x11drv_xinput2_disable(&d,1);
 /* x11_raw_mask_checked performs E,M,Y,C, release must follow. */
 T(release_after_roundtrip_and_mask,!strcmp(order,"ESYCEMYCL")&&data.x11_raw_peer_lease==0&&!selected);
 reset();x11drv_xinput2_enable(&d,1);clear_order();selection_error=1;x11drv_xinput2_disable(&d,1);
 T(async_deselect_error_retains,!strcmp(order,"ESYC")&&data.x11_raw_peer_lease==7&&selected);
 reset();x11drv_xinput2_enable(&d,1);clear_order();mask_mismatch=1;x11drv_xinput2_disable(&d,1);
 T(still_selected_mask_retains,!strcmp(order,"ESYCEMYC")&&data.x11_raw_peer_lease==7);
 reset();pXIGetSelectedEvents=NULL;x11drv_xinput2_enable(&d,1);clear_order();x11drv_xinput2_disable(&d,1);
 T(missing_optional_symbol_keeps_peer,!strcmp(order,"S")&&data.x11_raw_peer_lease==7);
 reset();reserve_fail=true;x11drv_xinput2_enable(&d,1);T(reserve_failure_preserves_native_selector,!strcmp(order,"RS")&&selected&&!data.x11_raw_peer_lease);
 reset();x11drv_xinput2_enable(&d,2);T(nonroot_unchanged_no_peer,!strcmp(order,"S")&&!data.x11_raw_peer_lease);
 reset();data.xinput2_rawinput=1;x11drv_xinput2_enable(&d,1);
 T(owner_selection_checked,!strcmp(order,"ESYC")&&data.x11_raw_root_checked&&!data.x11_raw_peer_lease);
 clear_order();x11drv_xinput2_disable(&d,1);T(owner_persistent_root_selection,!pos&&selected);
 reset();data.xinput2_rawinput=1;data.xinput2_minor=0;x11drv_xinput2_enable(&d,1);
 T(xi20_owner_fallback_unchanged,!strcmp(order,"S")&&!data.x11_raw_root_checked&&selected);
 reset();data.xinput2_rawinput=1;pXIGetSelectedEvents=NULL;x11drv_xinput2_enable(&d,1);
 T(no_optional_symbol_owner_fallback,!strcmp(order,"S")&&!data.x11_raw_root_checked&&selected);
 reset();data.xinput2_rawinput=1;selection_error=1;x11drv_xinput2_enable(&d,1);
 T(owner_async_selection_error,!strcmp(order,"ESYC")&&!data.x11_raw_root_checked);
 printf("X11_STAGE2A_DRIVER_ACTUAL %u controls\n",tests);return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='x11-stage2a-driver-') as d:
 exe=pathlib.Path(d)/'test'
 subprocess.run(['cc','-O2','-std=c11','-Wall','-Wextra','-Werror','-x','c','-o',str(exe),'-'],input=pre+funcs+'\n'+post,text=True,check=True)
 subprocess.run([str(exe)],check=True)
