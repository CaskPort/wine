#!/usr/bin/env python3
"""Extract actual driver delivery helper and verify exact protocol request fields."""
import pathlib,re,subprocess,tempfile,sys
p=pathlib.Path(sys.argv[1])
import hashlib
for name,digest in {'dlls/winex11.drv/mouse.c': '5dba4dd21f326d421784f2fd5b037fa76e279b8a67035ae992c58e26a8e6a849', 'dlls/winex11.drv/x11drv.h': '239c34567dc108c0994c69f4bad78530458e87a8e7e6f6c479a69ad15cb68cb8'}.items():assert hashlib.sha256((p/name).read_bytes()).hexdigest()==digest,name
s=(p/'dlls/winex11.drv/mouse.c').read_text()
def extract(name):
 m=re.search(r'(?m)^static (?:BOOL|void) '+name+r'\(',s);assert m,name
 i=s.index('{',m.start());j=i+1;depth=1
 while depth:depth+=(s[j]=='{')-(s[j]=='}');j+=1
 return s[m.start():j]
body=extract('x11_raw_owner_deliver')
assert 'data->x11_raw_sample = 0;' in extract('x11_raw_owner_publish')
assert 'X11_RAW_OWNER_TEST' not in body and 'NtUserSendHardwareInput' not in body
assert 'x11_raw_owner_deliver( thread_data, xev, &input );' in s
assert 'NtUserSendHardwareInput( 0, SEND_HWMSG_NO_MSG, &input, 0 );' in s
pre=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <stdbool.h>
#define __int64 long long
typedef int BOOL;
#define TRUE 1
#define FALSE 0
typedef struct {unsigned serial,send_event;void *data;} XGenericEventCookie;
typedef struct {int deviceid;} XIRawEvent;
typedef struct {struct {int dx,dy;unsigned time;} mi;} INPUT;
struct x11drv_thread_data {BOOL x11_raw_registered,x11_raw_armed;int x11_raw_master;unsigned __int64 x11_raw_generation,x11_raw_epoch,x11_raw_sample;void *display;};
struct x11_raw_motion_owner_deliver_request {unsigned hwnd;unsigned __int64 generation,epoch,sample;unsigned master,serial,processed;int dx,dy;unsigned time;};
struct x11_raw_motion_owner_deliver_reply {unsigned accepted,selected;};
static unsigned calls,revokes,fail,accepted=1;
static struct x11_raw_motion_owner_deliver_request sent;
static unsigned NtUserGetDesktopWindow(void){return 0x10020;}
static unsigned wine_server_user_handle(unsigned hwnd){return hwnd;}
static unsigned LastKnownRequestProcessed(void *display){assert(display==(void*)1);return 108;}
static int server_call(struct x11_raw_motion_owner_deliver_request *r,struct x11_raw_motion_owner_deliver_reply *reply){sent=*r;++calls;reply->accepted=accepted;return fail;}
#define SERVER_START_REQ(n) { struct n##_request request={0},*req=&request;struct n##_reply response={0},*reply=&response;
#define SERVER_END_REQ }
#define wine_server_call(r) server_call((r),reply)
#define TRACE(...) do {if(0)printf(__VA_ARGS__);}while(0)
static void x11_raw_owner_revoke(struct x11drv_thread_data *data){++revokes;data->x11_raw_registered=data->x11_raw_armed=FALSE;}
'''
# Xlib cookie serial is unsigned long, not unsigned; ensure driver's format is correct.
pre=pre.replace('unsigned serial,send_event;','unsigned long serial;unsigned send_event;')
post=r'''
static unsigned tests;
#define T(n,x) do{assert(x);puts(#n " PASS");++tests;}while(0)
int main(void){
 struct x11drv_thread_data d={.x11_raw_registered=1,.x11_raw_armed=1,.x11_raw_master=7,.x11_raw_generation=3,.x11_raw_epoch=4,.display=(void*)1};
 XIRawEvent e={7};XGenericEventCookie cookie={.serial=105,.data=&e};INPUT input={.mi={-19,13,789}};
 d.x11_raw_registered=0;x11_raw_owner_deliver(&d,&cookie,&input);T(unregistered_no_request,!calls&&!d.x11_raw_sample);d.x11_raw_registered=1;
 d.x11_raw_armed=0;x11_raw_owner_deliver(&d,&cookie,&input);T(unarmed_no_request,!calls&&!d.x11_raw_sample);d.x11_raw_armed=1;
 cookie.send_event=1;x11_raw_owner_deliver(&d,&cookie,&input);T(synthetic_no_request,!calls&&!d.x11_raw_sample);cookie.send_event=0;
 e.deviceid=8;x11_raw_owner_deliver(&d,&cookie,&input);T(wrong_master_no_request,!calls&&!d.x11_raw_sample);e.deviceid=7;
 INPUT zero={0};x11_raw_owner_deliver(&d,&cookie,&zero);T(zero_no_request,!calls&&!d.x11_raw_sample);
 x11_raw_owner_deliver(&d,&cookie,&input);T(first_exact_request,calls==1&&sent.hwnd==0x10020&&sent.generation==3&&sent.epoch==4&&sent.sample==1&&sent.master==7&&sent.serial==105&&sent.processed==108&&sent.dx==-19&&sent.dy==13&&sent.time==789);
 x11_raw_owner_deliver(&d,&cookie,&input);T(same_serial_distinct_counter,calls==2&&sent.sample==2);
 accepted=0;x11_raw_owner_deliver(&d,&cookie,&input);T(rejection_not_retried,calls==3&&sent.sample==3);
 fail=1;x11_raw_owner_deliver(&d,&cookie,&input);T(server_failure_not_retried,calls==4&&sent.sample==4);
 d.x11_raw_sample=~(unsigned __int64)0;x11_raw_owner_deliver(&d,&cookie,&input);
 T(counter_overflow_revoke,calls==4&&revokes==1&&!d.x11_raw_registered&&!d.x11_raw_armed);
 printf("X11_STAGE2B_DRIVER_ACTUAL %u controls\n",tests);
}
'''
with tempfile.TemporaryDirectory(prefix='x11-stage2b-driver-') as d:
 exe=pathlib.Path(d)/'test';subprocess.run(['cc','-O2','-std=c11','-Wall','-Wextra','-Werror','-x','c','-o',str(exe),'-'],input=pre+body+'\n'+post,text=True,check=True);subprocess.run([str(exe)],check=True)
