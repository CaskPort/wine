#!/usr/bin/env python3
"""Compile actual Stage2b admission, raw format, and per-target queue source.
A fake queue records the final message; this does not claim runtime delivery."""
import pathlib,re,subprocess,tempfile,sys,hashlib
p=pathlib.Path(sys.argv[1])
import hashlib
for name,digest in {'server/user.h': '397cc2bff7a286f87509e9659b9940b3679345d9467e6be847fc651323a0b34e', 'server/window.c': 'f7897248f215c5e7f22ed8cdf113144820c23e180abef23f9200164baff3e66a', 'server/protocol.def': '7c36ee37d6f5ca4295121977a60cd3b00d670cf8eae3422efe55b2ce95dff88b', 'server/queue.c': '49b6ca6854a5e3ba546d5017e338bb576029d46006e325e13ec1da83820e45c1'}.items():assert hashlib.sha256((p/name).read_bytes()).hexdigest()==digest,name
q=(p/'server/queue.c').read_text(); w=(p/'server/window.c').read_text()
def extract(s,name):
 m=re.search(r'(?m)^(?:static )?(?:bool|void|unsigned int) '+name+r'\(',s)
 assert m,name
 i=s.index('{',m.start());j=i+1;depth=1
 while depth:depth+=(s[j]=='{')-(s[j]=='}');j+=1
 return s[m.start():j]
def handler(s,name):
 m=re.search(r'(?m)^DECL_HANDLER\('+name+r'\)',s);assert m,name
 i=s.index('{',m.start());j=i+1;depth=1
 while depth:depth+=(s[j]=='{')-(s[j]=='}');j+=1
 return s[m.start():j]
assert '#define SERVER_PROTOCOL_VERSION 1000' in (p/'include/wine/server_protocol.h').read_text()
gen=(p/'server/request_handlers.h').read_text()
assert 'C_ASSERT( sizeof(struct x11_raw_motion_owner_deliver_request) == 64 );' in gen
assert 'C_ASSERT( sizeof(struct x11_raw_motion_owner_deliver_reply) == 16 );' in gen
block='\n'.join([extract(w,'is_x11_raw_owner_window'),extract(w,'is_x11_raw_sink_window'),
 extract(q,'rawmouse_init'),extract(q,'queue_rawinput_message'),
 extract(q,'x11_raw_serial_valid'),extract(q,'x11_raw_owner_ready'),
 extract(q,'x11_raw_external_foreground'),extract(q,'x11_raw_owner_deliver'),
 extract(q,'x11_raw_dispatch_motion'),handler(q,'x11_raw_motion_owner_deliver')])
# Actual owner path does not call generic hardware sender, mouse queue, or hooks.
actual_dispatch=extract(q,'x11_raw_dispatch_motion')
assert 'queue_rawinput_message(' in actual_dispatch
assert all(name not in actual_dispatch for name in ('queue_mouse_message(', 'send_hook_ll_message(', 'update_desktop_cursor_pos(', 'send_hardware_message('))
assert 'owner->last_sample = 0;' in extract(q,'x11_raw_owner_publish')
pre=r'''
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#define __int64 long long
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
#define MAKELONG(x,y) ((x)|((y)<<16))
#define HID_USAGE_GENERIC_MOUSE 2
#define HID_USAGE_PAGE_GENERIC 1
#define WINE_MOUSE_HANDLE 1
#define RIM_TYPEMOUSE 0
#define RIM_TYPEKEYBOARD 1
#define RIM_TYPEHID 2
#define RIM_INPUT 0
#define RIM_INPUTSINK 1
#define RIDEV_INPUTSINK 0x100
#define RIDEV_DEVNOTIFY 0x2000
#define WM_INPUT 0xff
#define WM_INPUT_DEVICE_CHANGE 0xfe
#define MOUSEEVENTF_MOVE 1
#define MOUSEEVENTF_WHEEL 0x800
#define MOUSEEVENTF_HWHEEL 0x1000
#define MOUSEEVENTF_XDOWN 0x80
#define MOUSEEVENTF_XUP 0x100
#define MOUSEEVENTF_ABSOLUTE 0x8000
#define MOUSEEVENTF_VIRTUALDESK 0x4000
#define MOUSE_MOVE_ABSOLUTE 1
#define MOUSE_VIRTUAL_DESKTOP 2
#define RI_MOUSE_LEFT_BUTTON_DOWN 1
#define RI_MOUSE_LEFT_BUTTON_UP 2
#define RI_MOUSE_RIGHT_BUTTON_DOWN 4
#define RI_MOUSE_RIGHT_BUTTON_UP 8
#define RI_MOUSE_MIDDLE_BUTTON_DOWN 16
#define RI_MOUSE_MIDDLE_BUTTON_UP 32
#define RI_MOUSE_BUTTON_4_DOWN 64
#define RI_MOUSE_BUTTON_4_UP 128
#define RI_MOUSE_BUTTON_5_DOWN 256
#define RI_MOUSE_BUTTON_5_UP 512
#define RI_MOUSE_WHEEL 1024
#define RI_MOUSE_HORIZONTAL_WHEEL 2048
#define XBUTTON1 1
#define XBUTTON2 2
#define IMDT_MOUSE 2
#define IMO_HARDWARE 1
#define NTUSER_OBJ_WINDOW 1
typedef unsigned int user_handle_t;
typedef size_t data_size_t;
typedef uintptr_t lparam_t;
struct rawinput {unsigned int type,device,wparam,usage;};
typedef struct {unsigned short usFlags,usButtonFlags,usButtonData;unsigned int ulRawButtons;int lLastX,lLastY;uintptr_t ulExtraInformation;} RAWMOUSE;
typedef struct {uintptr_t ExtraInformation;} RAWKEYBOARD;
typedef struct {unsigned dwCount,dwSizeHid;unsigned char bRawData[1];} RAWHID;
struct hw_msg_source {int device,origin;};
struct rawinput_message {struct thread *foreground;bool background_only;struct hw_msg_source source;unsigned int time,message,flags;struct rawinput rawinput;union {RAWKEYBOARD keyboard;RAWMOUSE mouse;RAWHID hid;} data;const void *hid_report;};
struct rawinput_device {unsigned int usage,flags;user_handle_t target;};
struct desktop;
struct winstation {struct desktop *input_desktop;};
struct x11_raw_owner {user_handle_t hwnd;unsigned __int64 generation,epoch,nonce_hi,nonce_lo,last_sample;unsigned int root,proof,master,fence;bool registered,armed;};
struct process {unsigned id;struct rawinput_device *rawinput_mouse,*rawinput_kbd;struct process *next;int rawinput_entry;};
struct thread {struct process *process;struct desktop *desktop;void *queue;};
struct window {user_handle_t handle;struct thread *thread;struct desktop *desktop;};
struct input_shared {user_handle_t focus,active;};
struct thread_input {struct input_shared *shared;};
struct desktop {struct winstation *winstation;struct window *top_window;struct x11_raw_owner x11_raw_owner;unsigned foreground_pid;struct thread_input *foreground_input;};
struct x11_raw_motion_owner_deliver_request {user_handle_t hwnd;unsigned __int64 generation,epoch,sample;unsigned int master,serial,processed;int dx,dy;unsigned int time;};
struct x11_raw_motion_owner_deliver_reply {unsigned int accepted,selected;};
#define DECL_HANDLER(n) static void handle_##n(const struct n##_request *req,struct n##_reply *reply)
struct hardware_msg_data {unsigned int flags;struct rawinput rawinput;};
struct message {user_handle_t win;unsigned int msg,wparam;lparam_t lparam;void *data;};
static struct winstation *visible;
static struct thread *current;
static unsigned x11_raw_peer_count;
static unsigned __int64 x11_raw_epoch=1;
static bool x11_raw_poisoned;
static struct process *rawinput_processes;
#define LIST_FOR_EACH_ENTRY(p,l,t,f) for((p)=*(l);(p);(p)=(p)->next)
static struct window *windows[10];
static struct window *get_user_object(user_handle_t h,int type){
 assert(type==NTUSER_OBJ_WINDOW);
 for(unsigned i=0;i<10;i++)if(windows[i]&&(windows[i]->handle&0xffff)==(h&0xffff))return windows[i];
 return NULL;
}
static struct desktop *get_thread_desktop(struct thread *t,unsigned access){assert(!access);return t->desktop;}
static void release_object(void *p){(void)p;}
static struct winstation *get_visible_winstation(void){return visible;}
static unsigned get_tick_count(void){return 123456;}
static struct rawinput_device *find_rawinput_device(struct process *p,unsigned int usage){(void)p;(void)usage;return NULL;}
static char *mem_append(void *p,const void *data,size_t len){if(len)memcpy(p,data,len);return (char*)p+len;}
static unsigned allocations,queued;
static bool fail_alloc;
static struct hw_msg_source source;
static unsigned timestamp;
static struct message *alloc_hardware_message(uintptr_t info,struct hw_msg_source s,unsigned int time,data_size_t size){
 assert(!info);source=s;timestamp=time;++allocations;if(fail_alloc)return NULL;
 struct message *m=calloc(1,sizeof(*m));assert(m);m->data=calloc(1,sizeof(struct hardware_msg_data)+size);assert(m->data);return m;
}
static struct {user_handle_t target;unsigned wparam,flags,time;int dx,dy;unsigned buttons,usflags;struct desktop *desktop;struct hw_msg_source source;} delivery[32];
static void queue_hardware_message(struct desktop *desktop,struct message *m,int always){
 struct hardware_msg_data *h=m->data;RAWMOUSE *r=(void *)(h+1);
 assert(always&&queued<32&&m->msg==WM_INPUT&&!m->lparam&&h->rawinput.type==RIM_TYPEMOUSE&&h->rawinput.device==1);
 delivery[queued].target=m->win;delivery[queued].wparam=m->wparam;delivery[queued].flags=h->flags;
 delivery[queued].dx=r->lLastX;delivery[queued].dy=r->lLastY;delivery[queued].buttons=r->usButtonFlags;
 delivery[queued].usflags=r->usFlags;delivery[queued].desktop=desktop;delivery[queued].source=source;delivery[queued].time=timestamp;
 ++queued;free(m->data);free(m);
}
'''
post=r'''
static unsigned tests;
#define T(name,x) do{assert(x);puts(#name " PASS");++tests;}while(0)
static struct winstation ws={0},otherws={0};
static struct desktop a={0},b={0},c={0};
static struct process op={.id=1},sp={.id=2},dp={.id=3},fp={.id=4},wp={.id=5},np={.id=6},zp={.id=7};
static struct thread owner={0},sink={0},normal={0},foreign={0},wrong={0},noqueue={0};
static struct window ow={0},sw={0},dw={0},fw={0},ww={0},nw={0};
static struct rawinput_device sd={.flags=RIDEV_INPUTSINK,.target=0x10041},dd={.target=0x10042},
 fd={.flags=RIDEV_INPUTSINK,.target=0x10043},wd={.flags=RIDEV_INPUTSINK,.target=0x10044},
 nd={.flags=RIDEV_INPUTSINK,.target=0x10045},zd={.flags=RIDEV_INPUTSINK};
static struct input_shared fg={0};
static struct thread_input fgi={&fg};
static struct x11_raw_motion_owner_deliver_request req={.hwnd=0x10040,.generation=2,.epoch=1,.sample=1,.master=7,.serial=101,.processed=102,.dx=-19,.dy=13,.time=456};
static struct x11_raw_motion_owner_deliver_reply run(struct thread *t,struct x11_raw_motion_owner_deliver_request r){
 current=t;struct x11_raw_motion_owner_deliver_reply out={0};handle_x11_raw_motion_owner_deliver(&r,&out);return out;
}
static bool reject(struct thread *t,struct x11_raw_motion_owner_deliver_request r){
 unsigned n=queued,al=allocations;unsigned __int64 last=a.x11_raw_owner.last_sample;
 struct x11_raw_motion_owner_deliver_reply out=run(t,r);
 return !out.accepted&&!out.selected&&queued==n&&allocations==al&&a.x11_raw_owner.last_sample==last;
}
int main(void){
 a.winstation=b.winstation=&ws;c.winstation=&otherws;ws.input_desktop=&a;otherws.input_desktop=&c;visible=&ws;
 owner=(struct thread){&op,&a,(void*)1};sink=(struct thread){&sp,&a,(void*)1};normal=(struct thread){&dp,&a,(void*)1};
 foreign=(struct thread){&fp,&b,(void*)1};wrong=(struct thread){&sp,&a,(void*)1};noqueue=(struct thread){&np,&a,NULL};
 ow=(struct window){0x10040,&owner,&a};sw=(struct window){0x10041,&sink,&a};dw=(struct window){0x10042,&normal,&a};
 fw=(struct window){0x10043,&foreign,&b};ww=(struct window){0x10044,&wrong,&a};nw=(struct window){0x10045,&noqueue,&a};
 a.top_window=&ow;windows[0]=&ow;windows[1]=&sw;windows[2]=&dw;windows[3]=&fw;windows[4]=&ww;windows[5]=&nw;
 rawinput_processes=&sp;sp.next=&dp;dp.next=&fp;fp.next=&wp;wp.next=&np;np.next=&zp;zp.next=&op;
 sp.rawinput_mouse=&sd;dp.rawinput_mouse=&dd;fp.rawinput_mouse=&fd;wp.rawinput_mouse=&wd;np.rawinput_mouse=&nd;zp.rawinput_mouse=&zd;
 a.x11_raw_owner=(struct x11_raw_owner){.hwnd=ow.handle,.generation=2,.epoch=1,.master=7,.fence=100,.registered=true,.armed=true};
 a.foreground_pid=op.id;
 T(wrong_thread,reject(&sink,req));T(wrong_desktop,reject(&foreign,req));
 struct x11_raw_motion_owner_deliver_request invalid=req;
 invalid.hwnd=0x40;T(truncated_owner,reject(&owner,invalid));invalid=req;invalid.generation=1;T(stale_generation,reject(&owner,invalid));
 invalid=req;invalid.epoch=0;T(stale_epoch,reject(&owner,invalid));invalid=req;invalid.master=8;T(wrong_master,reject(&owner,invalid));
 invalid=req;invalid.serial=99;T(stale_serial,reject(&owner,invalid));invalid=req;invalid.processed=0x100065;T(unbounded_serial,reject(&owner,invalid));
 invalid=req;invalid.dx=invalid.dy=0;T(zero_motion,reject(&owner,invalid));invalid=req;invalid.sample=0;T(zero_sequence,reject(&owner,invalid));
 a.x11_raw_owner.armed=false;T(unarmed,reject(&owner,req));a.x11_raw_owner.armed=true;
 a.x11_raw_owner.registered=false;T(unregistered,reject(&owner,req));a.x11_raw_owner.registered=true;
 x11_raw_peer_count=1;T(peer_reservation_blocks,reject(&owner,req));x11_raw_peer_count=0;
 ws.input_desktop=&b;T(inactive_desktop,reject(&owner,req));ws.input_desktop=&a;
 visible=&otherws;T(invisible_station,reject(&owner,req));visible=&ws;
 a.foreground_pid=dp.id;T(nonowner_foreground_pid,reject(&owner,req));a.foreground_pid=op.id;
 a.foreground_input=&fgi;fg.focus=sw.handle;T(nonowner_focus,reject(&owner,req));fg.focus=0;
 fg.active=dw.handle;T(nonowner_active,reject(&owner,req));fg.active=ow.handle;
 fg.focus=ow.handle;
 struct x11_raw_motion_owner_deliver_reply out=run(&owner,req);
 T(one_valid_same_desktop_sink,out.accepted&&out.selected==1&&queued==1&&allocations==1&&delivery[0].target==sw.handle);
 T(raw_format_and_origin,delivery[0].wparam==RIM_INPUTSINK&&delivery[0].flags==MOUSEEVENTF_MOVE&&delivery[0].dx==-19&&delivery[0].dy==13&&delivery[0].buttons==0&&delivery[0].usflags==0&&delivery[0].time==456&&delivery[0].desktop==&a&&delivery[0].source.device==IMDT_MOUSE&&delivery[0].source.origin==IMO_HARDWARE);
 T(exact_replay,reject(&owner,req));req.sample=2;
 out=run(&owner,req);T(same_x_serial_new_sample,out.accepted&&out.selected==1&&queued==2);
 invalid=req;invalid.sample=1;T(out_of_order_sequence,reject(&owner,invalid));
 req.sample=3;req.time=0;out=run(&owner,req);T(native_time_fallback,out.accepted&&delivery[2].time==123456);
 req.sample=4;sd.target=0x41;out=run(&owner,req);T(truncated_sink_target,out.accepted&&!out.selected&&queued==3);sd.target=sw.handle;
 req.sample=5;sw.thread=NULL;out=run(&owner,req);T(dead_sink_window,out.accepted&&!out.selected&&queued==3);sw.thread=&sink;
 req.sample=6;sd.flags=0x1000;out=run(&owner,req);T(exinputsink_alone_no_delivery,out.accepted&&!out.selected&&queued==3);sd.flags=RIDEV_INPUTSINK;
 req.sample=7;sw.desktop=&b;out=run(&owner,req);T(target_moved_desktop,out.accepted&&!out.selected&&queued==3);sw.desktop=&a;
 req.sample=8;fail_alloc=true;out=run(&owner,req);T(allocation_failure_not_retry,out.accepted&&out.selected==1&&queued==3);fail_alloc=false;
 T(allocation_failure_consumes_seq,reject(&owner,req));
 req.sample=9;a.foreground_input=NULL;a.foreground_pid=0;out=run(&owner,req);T(null_foreground_valid_sinks,out.accepted&&queued==4);
 req.sample=10;x11_raw_epoch=2;T(old_epoch_after_peer_transition,reject(&owner,req));req.epoch=2;
 T(no_rearm_after_epoch,reject(&owner,req));a.x11_raw_owner.epoch=2;a.x11_raw_owner.fence=110;
 T(stale_cookie_after_new_fence,reject(&owner,req));req.serial=111;req.processed=112;
 out=run(&owner,req);T(new_epoch_new_fence,out.accepted&&queued==5);
 req.sample=11;x11_raw_poisoned=true;T(poisoned_epoch,reject(&owner,req));x11_raw_poisoned=false;
 a.x11_raw_owner.generation=3;a.x11_raw_owner.last_sample=0;T(old_generation_after_republish,reject(&owner,req));req.generation=3;req.sample=1;
 out=run(&owner,req);T(new_generation_seq_reset,out.accepted&&queued==6);
 /* Normal foreground queue path still uses RIM_INPUT and default registration. */
 struct rawinput_message normal_msg={.foreground=&normal,.source={IMDT_MOUSE,IMO_HARDWARE},.time=456,.message=WM_INPUT,.flags=MOUSEEVENTF_MOVE};
 assert(rawmouse_init(&normal_msg.rawinput,&normal_msg.data.mouse,4,6,MOUSEEVENTF_MOVE,0,0));
 queue_rawinput_message(&a,&dp,&normal_msg);
 T(normal_default_foreground_unchanged,queued==7&&delivery[6].target==dw.handle&&delivery[6].wparam==RIM_INPUT);
 queue_rawinput_message(&a,&sp,&normal_msg);
 T(normal_background_sink_unchanged,queued==8&&delivery[7].target==sw.handle&&delivery[7].wparam==RIM_INPUTSINK);
 queue_rawinput_message(&a,&op,&normal_msg);T(normal_unregistered_unchanged,queued==8);
 printf("X11_STAGE2B_SERVER_ACTUAL %u controls\n",tests);
}
'''
with tempfile.TemporaryDirectory(prefix='x11-stage2b-source-') as d:
 exe=pathlib.Path(d)/'test'
 subprocess.run(['cc','-O2','-std=c11','-Wall','-Wextra','-Werror','-x','c','-o',str(exe),'-'],input=pre+block+'\n'+post,text=True,check=True)
 subprocess.run([str(exe)],check=True)
