#!/usr/bin/env python3
"""Compile exact extracted idle-close initialization and scheduling; no Wine build."""
import argparse,hashlib,re,subprocess,tempfile
from pathlib import Path

def body(text,signature):
    start=text.index(signature)
    brace=text.index('{',start);depth=1;i=brace+1
    while depth:
        ch=text[i];depth+=(ch=='{')-(ch=='}');i+=1
    return text[start:i]

def extract(root):
    s=(root/'server/winstation.c').read_text()
    o=(root/'server/object.c').read_text()
    h=(root/'server/user.h').read_text()
    f=(root/'server/file.h').read_text()
    p=(root/'include/wine/server_protocol.h').read_text()
    w=(root/'dlls/win32u/winstation.c').read_text()
    assert 'typedef __int64 timeout_t;' in p and 'typedef __int64 abstime_t;' in p
    assert 'timeout_t            close_timeout_val;' in h
    assert '#define TICKS_PER_SEC 10000000' in f
    assert 'if (ptr) mark_block_uninitialized( ptr, size );' in o
    assert 'memset( ptr, 0x55, size );' in o
    assert 'struct object *obj = mem_alloc( ops->size );' in o
    named=body(o,'static struct object *create_object_with_name(')
    assert named.index('return parent;')<named.index('alloc_object( params->ops )')<named.index('obj->ops->init( obj, params->init_data )')
    assert '.init          = desktop_init,' in s
    init=body(s,'static bool desktop_init( struct object *obj, const void *init_data )\n{')
    part=init[init.index('    desktop->close_timeout = NULL;'):init.index('    desktop->clip_flags = 0;')]
    assert part.count('desktop->close_timeout_val')<=1
    setter=re.search(r'^        if \(req->flags & SET_USER_OBJECT_SET_CLOSE_TIMEOUT\) desktop->close_timeout_val = req->close_timeout;$',s,re.M)[0]
    assert 'close_timeout = -(*(DWORD *)info * (ULONG64)TICKSPERSEC / 1000);' in w
    assert 'req->close_timeout = close_timeout;' in w
    assert s.count('desktop->close_timeout_val') in (2,3),'unexpected other timeout consumers'
    add=body(s,'static void add_desktop_thread(')
    add=add[add.index('    if (!thread->process->is_system)'):add.index('    /* if thread process')]
    remove=body(s,'static void remove_desktop_user(')
    assert 'desktop->users == process->running_threads && !desktop->close_timeout' in remove
    assert 'desktop->close_timeout_val, close_desktop_timeout, desktop' in remove
    close=body(s,'static void close_desktop_timeout(')
    assert 'post_desktop_message( desktop, WM_CLOSE, 0, 0 );' in close
    timeout=body(f,'static inline abstime_t timeout_to_abstime(')
    reverse=body(f,'static inline timeout_t abstime_to_timeout(')
    return part,setter,add,remove,close,timeout,reverse,body(o,'void mark_block_uninitialized(')

PRE=r'''
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <assert.h>
typedef int64_t timeout_t;
typedef int64_t abstime_t;
#define TICKS_PER_SEC 10000000
#define SET_USER_OBJECT_SET_CLOSE_TIMEOUT 8
#define WM_CLOSE 16
struct timeout_user { timeout_t when; };
struct process { unsigned running_threads; int is_system; };
struct thread { struct process *process; };
struct desktop {
    void *close_timeout;
    timeout_t close_timeout_val;
    void *foreground_input;
    unsigned foreground_pid,users;
    int obj;
};
static timeout_t monotonic_time=123456789000LL;
static struct timeout_user token;
static struct process manager={.running_threads=3};
static struct process *owner=&manager;
static unsigned schedules,cancels,unlinks,messages;
static timeout_t scheduled;
static void *add_timeout_user(timeout_t when,void (*cb)(void*),void *arg){
    assert(cb && arg);schedules++;scheduled=when;token.when=when;return &token;
}
static void remove_timeout_user(void *u){assert(u==&token);cancels++;}
static struct process *get_top_window_owner(struct desktop *d){assert(d);return owner;}
static void unlink_named_object(int *o){assert(o);unlinks++;}
static void post_desktop_message(struct desktop *d,int msg,int w,int l){
    assert(d && msg==WM_CLOSE && !w && !l);messages++;
}
'''
POST=r'''
static unsigned failed,passed;
static void check(const char *name,int yes){
    printf("%s %s\n",yes?"PASS":"FAIL",name);
    if(yes)passed++;else failed++;
}
int main(void){
    struct desktop d,other;struct process user={0},sys={.is_system=1};
    struct thread ut={&user},st={&sys};
    mark_block_uninitialized(&d,sizeof(d));init(&d);
    check("default_initialized",d.close_timeout_val==-TICKS_PER_SEC);
    d.users=4;remove_desktop_user(&d,&ut);
    check("default_schedule",schedules==1 && scheduled==-TICKS_PER_SEC &&
          timeout_to_abstime(scheduled)==-monotonic_time-TICKS_PER_SEC);
    check("timeout_roundtrip",abstime_to_timeout(timeout_to_abstime(-TICKS_PER_SEC))==-TICKS_PER_SEC);
    check("positive_absolute_not_relative",timeout_to_abstime(INT64_C(0x5555555555555555))==INT64_C(0x5555555555555555));
    add_user(&d,&ut);
    check("new_user_cancels_pending",d.users==4 && !d.close_timeout && cancels==1);
    set_close(&d,SET_USER_OBJECT_SET_CLOSE_TIMEOUT,-5*TICKS_PER_SEC);
    remove_desktop_user(&d,&ut);
    check("explicit_five_second_override",scheduled==-5*TICKS_PER_SEC && schedules==2);
    add_user(&d,&ut);set_close(&d,SET_USER_OBJECT_SET_CLOSE_TIMEOUT,0);
    remove_desktop_user(&d,&ut);
    check("explicit_zero_immediate",scheduled==0 && timeout_to_abstime(scheduled)==-monotonic_time);
    close_desktop_timeout(&d);
    check("close_callback_not_kill",!d.close_timeout && unlinks==1 && messages==1);
    set_close(&d,0,-7*TICKS_PER_SEC);
    check("unrelated_flags_preserve_override",d.close_timeout_val==0);
    add_user(&d,&st);
    check("system_user_not_counted",d.users==3);
    d.users=5;remove_desktop_user(&d,&ut);
    check("other_desktop_users_no_schedule",d.users==4 && schedules==3);
    owner=NULL;d.users=1;remove_desktop_user(&d,&ut);
    check("no_owner_no_schedule",d.users==0 && schedules==3);
    owner=&manager;d.users=4;d.close_timeout=&token;
    remove_desktop_user(&d,&ut);
    check("pending_timeout_not_duplicated",schedules==3);
    mark_block_uninitialized(&other,sizeof(other));init(&other);
    check("fresh_independent_desktop",other.close_timeout_val==-TICKS_PER_SEC && d.close_timeout_val==0);
    printf("summary %u pass %u fail\n",passed,failed);
    return failed?1:0;
}
'''
def main():
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('--expect-red',action='store_true');a=p.parse_args()
    init,setter,add,remove,close,timeout,reverse,poison=extract(a.source)
    source=PRE+'\n'+poison+'\n'+timeout+'\n'+reverse+'\n'+close+'\n'+remove+'\n'
    source+='static void init(struct desktop *desktop){\n'+init+'}\n'
    source+='static void set_close(struct desktop *desktop,unsigned flags,timeout_t t){\nstruct {unsigned flags;timeout_t close_timeout;} data={flags,t}, *req=&data;\n'+setter+'\n}\n'
    source+='static void add_user(struct desktop *desktop,struct thread *thread){\n'+add+'\n}\n'+POST
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/'w.c';exe=Path(d)/'w';f.write_text(source)
        subprocess.run(['gcc','-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-ftrivial-auto-var-init=pattern',str(f),'-o',str(exe)],check=True)
        r=subprocess.run([exe],capture_output=True,text=True);print(r.stdout,end='')
        failed={l.removeprefix('FAIL ') for l in r.stdout.splitlines() if l.startswith('FAIL ')}
        if a.expect_red:
            assert r.returncode==1 and failed=={'default_initialized','default_schedule','fresh_independent_desktop'},failed
        else:assert r.returncode==0 and not failed,failed
        print('SOURCE_EXTRACTED_DESKTOP_TIMEOUT_PASS', 'expected-old-red' if a.expect_red else 'candidate-green')
if __name__=='__main__':main()
