#!/usr/bin/env python3
"""Extract actual Stage2a server implementation. Only diagnostic admission, no raw delivery."""
import pathlib,sys,re,subprocess,tempfile,hashlib
p=pathlib.Path(sys.argv[1])
pins={"server/user.h":"b1468d53a931df71e6f2bfcb72b428c32e7abda8f6813a9ed5611d6f3d397ffa","server/thread.h":"64bfe45fd5e179ec952cf3f3aac2ae7af1a9f70ffb1555d5ecb3b2fbe24b22c2","server/thread.c":"95c1f256d9fb27ccedb6da3853935e7f8200f1d84f69053c04db27bf7140b283","server/winstation.c":"68bbf0e98f611148ffecfc770d48992bc290b4fd37a4f5722089fed0c735f88b","server/window.c":"961eebc2736f9cd751a8a87a8a93a2fe9c4e009ee898ca6609f10a68031d4bda","server/protocol.def":"ee457b5cc3c7c2b1dba3b5da477da42ccf2b7c7747efcdced57271d26227a1cd","server/queue.c":"c57150f170c36f83c8fd18feda3a0a28e2bf8c5c7a19cbde55e6702ee0210ac1"}
for name,digest in pins.items():assert hashlib.sha256((p/name).read_bytes()).hexdigest()==digest,name
q=(p/'server/queue.c').read_text();w=(p/'server/window.c').read_text()
start=q.index('/* Root raw subscriptions are global:')
end=q.index('/* send a hardware message to a thread queue */',start)
block=q[start:end]
assert 'queue_hardware_message(' not in block and 'dispatch_rawinput_message(' not in block and 'queue_mouse_message(' not in block
def extract(s,name):
 m=re.search(r'(?m)^bool '+name+r'\(',s);assert m
 i=s.index('{',m.start());j=i+1;depth=1
 while depth:depth+=(s[j]=='{')-(s[j]=='}');j+=1
 return s[m.start():j]
auth=extract(w,'is_x11_raw_owner_window')
generated=(p/'server/request_handlers.h').read_text()
for name,size in [('x11_raw_motion_peer_request',24),('x11_raw_motion_peer_reply',24),
                  ('x11_raw_motion_owner_publish_request',56),('x11_raw_motion_owner_publish_reply',32),
                  ('x11_raw_motion_owner_request',64),('x11_raw_motion_owner_reply',32)]:
 assert f'C_ASSERT( sizeof(struct {name}) == {size} );' in generated,name
assert '#define SERVER_PROTOCOL_VERSION 999' in (p/'include/wine/server_protocol.h').read_text()
pre=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <limits.h>
#include <string.h>
#define __int64 long long
#define WM_NULL 0
typedef unsigned int user_handle_t;
struct thread;
struct window {user_handle_t handle;struct thread *thread;};
struct desktop;
struct winstation {struct desktop *input_desktop;};
struct x11_raw_owner {
 user_handle_t hwnd;
 unsigned __int64 generation,epoch,nonce_hi,nonce_lo;
 unsigned int root,proof,master,fence;
 bool registered,armed;
};
struct desktop {struct winstation *winstation;struct window *top_window;struct x11_raw_owner x11_raw_owner;};
struct thread {struct desktop *desktop;unsigned __int64 x11_raw_peer_lease;};
static struct thread *current;
static struct winstation *visible;
static struct winstation *get_visible_winstation(void){return visible;}
static struct desktop *get_thread_desktop(struct thread *t,unsigned int a){(void)a;return t->desktop;}
static void release_object(void *o){(void)o;}
static unsigned int wakes;
static struct desktop *wake_desktop;
static void post_desktop_message(struct desktop *d,unsigned int msg,unsigned long wp,unsigned long lp){assert(msg==WM_NULL&&!wp&&!lp);++wakes;wake_desktop=d;}
struct x11_raw_motion_peer_request {unsigned int reserve;unsigned __int64 lease;};
struct x11_raw_motion_peer_reply {unsigned __int64 lease;unsigned int accepted;};
struct x11_raw_motion_owner_publish_request {user_handle_t hwnd;unsigned __int64 nonce_hi,nonce_lo;unsigned int root,proof,master,xi_major,xi_minor,relative_xy;};
struct x11_raw_motion_owner_publish_reply {unsigned __int64 generation,epoch;unsigned int accepted,armed;};
struct x11_raw_motion_owner_request {user_handle_t hwnd;unsigned __int64 generation,epoch;unsigned int operation,master,fence,serial,processed;int dx,dy;};
struct x11_raw_motion_owner_reply {unsigned __int64 generation,epoch;unsigned int accepted,armed;};
#define X11_RAW_OWNER_QUERY 1
#define X11_RAW_OWNER_ARM 2
#define X11_RAW_OWNER_TEST 3
#define X11_RAW_OWNER_REVOKE 4
#define DECL_HANDLER(n) static void handle_##n(const struct n##_request *req,struct n##_reply *reply)
'''
post=r'''
static unsigned tests;
#define T(name,x) do{assert(x);puts(#name " PASS");++tests;}while(0)
static struct winstation station={0}, other_station={0};
static struct desktop a={0},b={0},c={0};
static struct thread owner={0},peer={0},other={0},foreign={0};
static struct window aw={0},bw={0};
static struct x11_raw_motion_owner_publish_request offering={.hwnd=0x10020,.nonce_hi=1,.nonce_lo=2,.root=100,.proof=101,.master=7,.xi_major=2,.xi_minor=2,.relative_xy=1};
static struct x11_raw_motion_owner_publish_reply publish(struct thread *t,struct x11_raw_motion_owner_publish_request r){
    current=t;struct x11_raw_motion_owner_publish_reply out={0};handle_x11_raw_motion_owner_publish(&r,&out);return out;
}
static struct x11_raw_motion_owner_reply operate(struct thread *t,struct x11_raw_motion_owner_request r){
    current=t;struct x11_raw_motion_owner_reply out={0};handle_x11_raw_motion_owner(&r,&out);return out;
}
static struct x11_raw_motion_peer_reply reserve(struct thread *t,unsigned int begin,unsigned __int64 lease){
    current=t;struct x11_raw_motion_peer_request r={begin,lease};struct x11_raw_motion_peer_reply out={0};handle_x11_raw_motion_peer(&r,&out);return out;
}
int main(void){
    a.winstation=&station;b.winstation=&station;c.winstation=&other_station;station.input_desktop=&a;other_station.input_desktop=&c;visible=&station;
    owner.desktop=&a;peer.desktop=&a;other.desktop=&b;foreign.desktop=&c;aw.handle=0x10020;aw.thread=&owner;a.top_window=&aw;bw.handle=0x10040;bw.thread=&other;b.top_window=&bw;
    T(foreign_publish_rejected,!publish(&peer,offering).accepted);
    struct x11_raw_motion_owner_publish_request invalid=offering;invalid.hwnd=0x20;
    T(truncated_hwnd_rejected,!publish(&owner,invalid).accepted);
    invalid=offering;invalid.xi_minor=0;T(xi20_rejected,!publish(&owner,invalid).accepted);
    invalid=offering;invalid.nonce_hi=invalid.nonce_lo=0;T(no_nonce_rejected,!publish(&owner,invalid).accepted);
    invalid=offering;invalid.proof=invalid.root;T(root_as_proof_rejected,!publish(&owner,invalid).accepted);
    struct x11_raw_motion_owner_publish_reply pub=publish(&owner,offering);
    T(owner_publish,pub.accepted&&pub.generation&&!pub.armed);
    struct x11_raw_motion_owner_request req={.hwnd=offering.hwnd,.generation=pub.generation,.epoch=pub.epoch,.master=7,.operation=X11_RAW_OWNER_TEST,.serial=101,.processed=102,.dx=23,.dy=-11};
    T(no_fence_rejected,!operate(&owner,req).accepted);
    req.operation=X11_RAW_OWNER_QUERY;T(owner_ready,operate(&owner,req).accepted);
    req.operation=X11_RAW_OWNER_ARM;req.fence=100;req.processed=100;
    T(owner_armed,operate(&owner,req).accepted);
    req.operation=X11_RAW_OWNER_TEST;req.serial=99;req.processed=102;
    T(old_cookie_rejected,!operate(&owner,req).accepted);
    req.serial=100;T(new_cookie_accepted,operate(&owner,req).accepted);
    req.dx=req.dy=0;T(zero_sample_rejected,!operate(&owner,req).accepted);req.dx=23;
    req.master=8;T(wrong_master_rejected,!operate(&owner,req).accepted);req.master=7;
    T(foreign_test_rejected,!operate(&peer,req).accepted);
    struct x11_raw_motion_peer_reply lp=reserve(&peer,1,0);
    T(peer_reserved_before_select,lp.accepted&&lp.lease&&x11_raw_peer_count==1);
    T(inflight_owner_epoch_rejected,!operate(&owner,req).accepted);
    T(nested_peer_idempotent,reserve(&peer,1,0).lease==lp.lease&&x11_raw_peer_count==1);
    struct x11_raw_motion_peer_reply lq=reserve(&other,1,0);
    T(other_desktop_blocks,lq.accepted&&x11_raw_peer_count==2&&!operate(&owner,req).accepted);
    T(invalid_release_keeps_peer,!reserve(&peer,0,lp.lease+1).accepted&&x11_raw_peer_count==2);
    T(wrong_thread_release_keeps_peer,!reserve(&foreign,0,lp.lease).accepted&&x11_raw_peer_count==2);
    T(one_peer_release,reserve(&peer,0,lp.lease).accepted&&x11_raw_peer_count==1);
    T(remaining_other_desktop_blocks,!operate(&owner,req).accepted);
    wakes=0;req.operation=X11_RAW_OWNER_QUERY;
    T(last_peer_release_wakes_owner,reserve(&other,0,lq.lease).accepted&&x11_raw_peer_count==0&&wakes==1&&wake_desktop==&a);
    struct x11_raw_motion_owner_reply now=operate(&owner,req);req.epoch=now.epoch;
    T(new_epoch_requires_fence,now.accepted&&!now.armed);
    req.operation=X11_RAW_OWNER_ARM;req.fence=200;req.processed=200;
    lp=reserve(&peer,1,0);
    T(peer_activation_races_fence,!operate(&owner,req).accepted);
    x11_raw_motion_thread_gone(&peer);x11_raw_motion_thread_gone(&peer);
    T(actual_peer_cleanup_idempotent,x11_raw_peer_count==0&&!peer.x11_raw_peer_lease);
    req.operation=X11_RAW_OWNER_QUERY;now=operate(&owner,req);req.epoch=now.epoch;
    req.operation=X11_RAW_OWNER_ARM;T(rearm_after_cleanup,operate(&owner,req).accepted);
    req.operation=X11_RAW_OWNER_TEST;req.serial=199;req.processed=201;
    T(old_delayed_sample_rejected,!operate(&owner,req).accepted);
    req.serial=200;T(new_external_sample_admitted,operate(&owner,req).accepted);
    station.input_desktop=&b;x11_raw_motion_desktop_changed();
    T(inactive_desktop_rejected,!operate(&owner,req).accepted);
    station.input_desktop=&a;x11_raw_motion_desktop_changed();
    T(returning_desktop_stale_epoch_rejected,!operate(&owner,req).accepted);
    req.operation=X11_RAW_OWNER_QUERY;now=operate(&owner,req);req.epoch=now.epoch;
    req.operation=X11_RAW_OWNER_ARM;req.fence=0xfffffffeu;req.processed=0;
    T(serial_wrap_fence_valid,operate(&owner,req).accepted);
    req.operation=X11_RAW_OWNER_TEST;req.serial=0;req.processed=1;
    T(serial_wrap_sample_valid,operate(&owner,req).accepted);
    req.serial=0xfffffffdu;T(serial_wrap_old_rejected,!operate(&owner,req).accepted);
    req.serial=0;req.processed=0x100001u;T(unbounded_serial_rejected,!operate(&owner,req).accepted);
    x11_raw_motion_window_gone(&a,0x10021);T(unrelated_hwnd_no_revoke,a.x11_raw_owner.registered);
    x11_raw_motion_window_gone(&a,aw.handle);T(owner_window_gone_revokes,!a.x11_raw_owner.registered&&!operate(&owner,req).accepted);
    offering.nonce_hi=9;pub=publish(&owner,offering);T(new_generation_after_loss,pub.accepted&&pub.generation!=req.generation&&!operate(&owner,req).accepted);
    lp=reserve(&owner,1,0);T(owner_peer_reservation_blocks_publish,lp.accepted&&!publish(&owner,offering).accepted);
    x11_raw_motion_thread_gone(&owner);
    x11_raw_epoch=~(unsigned __int64)0;x11_raw_invalidate();T(epoch_overflow_fails_closed,x11_raw_poisoned&&!publish(&owner,offering).accepted);
    puts("SERVER_PROTOCOL_GENERATED_24_56_64");
    printf("X11_STAGE2A_SERVER_ACTUAL %u controls\n",tests);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='x11-stage2a-source-') as d:
    exe=pathlib.Path(d)/'test'
    subprocess.run(['cc','-O2','-std=c11','-Wall','-Wextra','-Werror','-x','c','-o',str(exe),'-'],input=pre+auth+'\n'+block+'\n'+post,text=True,check=True)
    subprocess.run([str(exe)],check=True)
