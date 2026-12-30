"""Synthetic oracle controls, actual old trace parser and exact fixture source checks."""
import argparse,copy,hashlib,io,json,struct,unittest,zipfile
from pathlib import Path
import desktop_trace as t,desktop_oracle as o,desktop_archive as admission
def fixture(mode='default',exit=True):
    r=dict(child_win=20,owner_win=10,child_host=200,owner_host=100,
           owner_alive_when_child_ready=True,child_alive_when_ready=True,same_owner_before_child_exit=True,same_server=True,
           child_exit_proven=True,enumerated_count=2,late_enumerated_count=2,external_close_or_kill=False,owner_exit_elapsed=11 if exit else None,
           child_exit_elapsed=10,owner_still_alive_at_bound=not exit,observed_after_child_exit=8,owner_rc=0)
    e=[['map',10,11,100],['map',20,21,200]]
    if mode!='default':
        e.append(['set_timeout',21,'+2.5000000' if mode=='explicit2500' else '0'])
        r['owner_exit_elapsed']=12.5 if mode=='explicit2500' else 10.1
    e.extend([['self_exit',21,'ffffffff',0],['died',20]])
    if exit:e.extend([['self_exit',11,'ffffffff',0],['died',10]])
    return r,e
class Oracle(unittest.TestCase):
    def test_gui_subsystem(self):
        raw=bytearray(512);raw[:2]=b'MZ';struct.pack_into('<I',raw,0x3c,0x80)
        raw[0x80:0x84]=b'PE\0\0';struct.pack_into('<H',raw,0x84,0x8664)
        struct.pack_into('<HH',raw,0x80+20,240,2)
        struct.pack_into('<H',raw,0x80+24,0x20b)
        struct.pack_into('<H',raw,0x80+24+68,2)
        self.assertEqual(o.pe64_gui(bytes(raw)),2)
        for off,val in [(0x80+24+68,3),(0x84,0x14c),(0x80+24,0x10b),(0x80+22,0x2002),(0x80+20,69)]:
            bad=bytearray(raw);struct.pack_into('<H',bad,off,val)
            with self.assertRaises(ValueError):o.pe64_gui(bytes(bad))
        for bad in (bytes(raw[:80]), b'not a PE'):
            with self.assertRaises(ValueError):o.pe64_gui(bad)
    def test_extracted_enumeration(self):
        import subprocess,tempfile
        child=Path(__file__).with_name('desktop_child.c').read_text()
        part=child[child.index('struct enum_receipt'):child.index('int wmain')]
        # Actual extracted callback and receipt logic, simulated Win32 API
        # admission and window identities (not a Wine runtime test).
        pre=r"""
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <setjmp.h>
#include <assert.h>
typedef uint32_t DWORD;
typedef uintptr_t HWND;
typedef uintptr_t HDESK;
typedef intptr_t LPARAM;
typedef int BOOL;
#define CALLBACK
#define TRUE 1
#define FALSE 0
#define ERROR_SUCCESS 0
static jmp_buf j;
static DWORD err;
static int kind;
static char message[256],reason[128];
static DWORD GetCurrentProcessId(void){return 42;}
static void SetLastError(DWORD e){err=e;}
static DWORD GetLastError(void){return err;}
static void line(const char *s){snprintf(message,sizeof(message),"%s",s);}
static void fail(const char *s){snprintf(reason,sizeof(reason),"%s",s);longjmp(j,1);}
static unsigned foreign_calls;
static void foreign_identity(DWORD p,DWORD t,HWND h){assert(p==99&&t==1&&h==3);foreign_calls++;}
static DWORD GetWindowThreadProcessId(HWND h,DWORD *p){
    if(h==4){*p=0;return 0;}*p=h==1?17:h==2?42:99;return 1;
}
static int IsWindowVisible(HWND h){return h==3&&kind==2;}
static int EnumDesktopWindows(HDESK d,BOOL (*cb)(HWND,LPARAM),LPARAM p){
    if(d!=7){err=5;return 0;}
    if(!cb(1,p))return 0;
    if(kind!=4&&!cb(2,p))return 0;
    if((kind==2||kind==3)&&!cb(3,p))return 0;
    if(kind==5&&!cb(4,p))return 0;
    return 1;
}
"""
        post=r"""
int main(void){
    assert(inspect_windows(7,17,2)==2);
    if(!setjmp(j)){inspect_windows(1,17,2);assert(0);}
    assert(strstr(message,"ENUM_API_FAILURE error=5 callbacks=0"));assert(strstr(reason,"explicit read"));
    for(kind=2;kind<=5;kind++){
        if(!setjmp(j)){inspect_windows(7,17,2);assert(0);}
        assert(strstr(message,"ENUM_OWNER_FAILURE"));assert(strstr(reason,"window identity"));
        if(kind==2)assert(strstr(message,"foreign_visible=1"));
        if(kind==3)assert(strstr(message,"foreign_visible=0"));
        if(kind==4)assert(strstr(message,"saw_child=0"));
        if(kind==5)assert(strstr(message,"invalid=1"));
    }
    assert(foreign_calls==2);
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'callback.c';exe=Path(d)/'callback';p.write_text(pre+part+post)
            subprocess.run(['gcc','-std=c11','-Wall','-Wextra','-Werror',str(p),'-o',str(exe)],check=True)
            subprocess.run([exe],check=True)
    def test_candidate_pins(self):
        p=Path(__file__).with_name('desktop_pins.json')
        raw=json.loads(p.read_text())
        if raw['candidate'] is None:
            with self.assertRaises(ValueError):admission.read_pins(p)
        else:
            admission.read_pins(p)
            for k in ('head','run','pr','applied_winstation_sha','artifact','branch','merge','patch_tree','series_sha','outer_size','outer_sha','inner_sha'):
                bad=copy.deepcopy(raw['candidate']);bad[k]=None
                with self.assertRaises(ValueError):admission.validate_candidate(bad)
            for k in ('artifact','size','sha'):
                bad=copy.deepcopy(raw['candidate']);bad['boot'][k]=None
                with self.assertRaises(ValueError):admission.validate_candidate(bad)
            for n in (0,raw['candidate']['outer_size']):
                bad=copy.deepcopy(raw['candidate']);bad['inner_size']=n
                with self.assertRaises(ValueError):admission.validate_candidate(bad)
    def test_routes(self):
        for m in o.MODES:
            self.assertEqual(o.verdict(m,'candidate',*fixture(m)),'EXPECTED_OWNER_EXIT')
        self.assertEqual(o.verdict('default','baseline',*fixture(exit=False)),'BASELINE_DEFAULT_HELD_RED')
        self.assertEqual(o.verdict('default','baseline',*fixture()),'BASELINE_DEFAULT_RED_NOT_REPRODUCED')
    def test_reject_false_green(self):
        r,e=fixture()
        for k in ('owner_alive_when_child_ready','child_alive_when_ready','same_owner_before_child_exit','same_server','child_exit_proven'):
            x=copy.deepcopy(r);x[k]=False
            with self.assertRaises(ValueError):o.verdict('default','candidate',x,e)
        for k,v in [('external_close_or_kill',True),('owner_rc',1),('owner_exit_elapsed',10),('owner_host',201),('enumerated_count',0),('late_enumerated_count',0)]:
            with self.assertRaises(ValueError):o.verdict('default','candidate',{**r,k:v},e)
        for x in (e[:-1],e[:2]+e[3:],e+[['map',10,11,101]],e+[['set_timeout',21,'0']]):
            with self.assertRaises(ValueError):o.verdict('default','candidate',r,x)
    def test_explicit(self):
        r,e=fixture('explicit2500')
        with self.assertRaises(ValueError):o.verdict('explicit2500','candidate',r,[x for x in e if x[0]!='set_timeout'])
        with self.assertRaises(ValueError):o.verdict('explicit2500','candidate',{**r,'owner_exit_elapsed':11},e)
    def test_immediate_os_teardown_skew(self):
        r,e=fixture('explicit0')
        r.update(owner_exit_elapsed=9.9,owner_exit_during_child_os_teardown=True,child_done_before_owner_exit=True)
        e.remove(['died',20]);e.append(['died',20])
        self.assertEqual(o.verdict('explicit0','candidate',r,e),'EXPECTED_OWNER_EXIT')
        with self.assertRaises(ValueError):o.verdict('explicit0','candidate',{**r,'child_done_before_owner_exit':False},e)
        with self.assertRaises(ValueError):o.verdict('explicit0','candidate',{**r,'owner_exit_elapsed':9.5},e)
    def test_receipt(self):
        raw=b'DESKTOP_READY default dot-default 20 10 111 222 0 1\nDESKTOP_DONE 20 1\n'
        self.assertEqual(o.receipt(raw,'default','dot-default',True)['owner_win'],10)
        for x in (raw.replace(b'20 10',b'20 20'),raw.replace(b'111 222',b'111 111'),raw.replace(b'DONE 20',b'DONE 21'),raw.replace(b'222 0 1',b'222 0 0'),raw.replace(b'DONE 20 1',b'DONE 20 0'),raw+b'CHILD_FAIL foo\n'):
            with self.assertRaises(ValueError):o.receipt(x,'default','dot-default',True)
    def test_trace(self):
        raw=(b'0015: init_first_thread( unix_pid=200, unix_tid=200, debug_level=0 )\n'
             b'0015: init_first_thread() = 0 { pid=0014, tid=0015, server_start=123 }\n'
             b'0015: set_user_object_info( handle=00aa, flags=00000004, obj_flags=00000000, close_timeout=+2.5000000 )\n'
             b'0015: set_user_object_info() = 0 { is_desktop=1, old_obj_flags=0 }\n'
             b'0015: terminate_process( handle=ffffffff, exit_code=0 )\n'
             b'0015: terminate_process() = 0 { self=1, exit_code=0 }\n'
             b'0014: *process killed*\n')
        f=t.Filter()
        for i in range(0,len(raw),11):f.feed(raw[i:i+11])
        f.finish();_,r=f.snapshot()
        self.assertEqual(r['process_events'],[['map',20,21,200],['set_timeout',21,'+2.5000000'],['self_exit',21,'ffffffff',0],['died',20]])
        self.assertIsNone(r['error'])
def actual(path):
    raw=path.read_bytes();assert hashlib.sha256(raw).hexdigest()=='50157186f5b6ff8ab3f3cbf7628730166c161b462d7261e82335f7b686a1054d'
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        with zipfile.ZipFile(io.BytesIO(z.read('idle-evidence.zip'))) as inner:
            trace=inner.read('foreground_idle45/server.log')
    f=t.Filter()
    for i in range(0,len(trace),65536):f.feed(trace[i:i+65536])
    f.finish();_,r=f.snapshot()
    assert ['map',0x20,0x24,3232] in r['process_events']
    assert ['self_exit',0x44,'ffffffff',0] in r['process_events']
    assert ['died',0x40] in r['process_events'];assert r['raw_bytes']==8673307
    print('authentic old server request/reply lifecycle parser PASS')
def failed_fixture(path):
    raw=path.read_bytes()
    assert len(raw)==16814 and hashlib.sha256(raw).hexdigest()=='ff69e6002c9503da90d61d00334fe8a6f814224eefd27a2c79a9c645a0deb808'
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        assert outer.namelist()==['desktop-evidence.zip']
        with zipfile.ZipFile(io.BytesIO(outer.read('desktop-evidence.zip'))) as z:
            assert b'PE32+ executable (console) x86-64' in z.read('pe.txt')
            for role,visible in [('baseline',0),('candidate',1)]:
                r=json.loads(z.read(role+'/result.json'))
                b=z.read(role+'/explicit2500.txt')
                assert b'ENUM_OWNER_FAILURE count=11 owner_windows=6 child_windows=3 saw_child=1 invalid=0 foreign_pid=400 ' in b
                assert f'foreign_visible={visible}\nCHILD_FAIL named desktop window identity 0\n'.encode() in b
                assert r['status']=='NOT_PROVEN' and r['cleanup_proven'] and r['frozen_before_cleanup']
                assert r['failure']=='child ready missing' and len(r['cases'])==1 and not r['cases'][0]['samples']
                events=json.loads(z.read(role+'/frozen-server-stream.json'))['process_events']
                child=['self_exit',384,'ffffffff',2]; foreign=['self_exit',404,'ffffffff',0]
                assert [e[1] for e in events if e[0]=='map' and e[2]==384]==[380]
                assert [e[1] for e in events if e[0]=='map' and e[2]==404]==[400]
                ci=next(i for i,e in enumerate(events) if e[:3]==['map',380,384])
                fi=next(i for i,e in enumerate(events) if e[:3]==['map',400,404])
                assert ci<fi<events.index(child)<events.index(foreign)
                try:o.receipt(b,'explicit2500','dot-idle-explicit2500')
                except ValueError:pass
                else:raise AssertionError('old actual red became green')
    print('authentic CUI fixture red retained; observed foreign lifetime follows failed child, executable identity unproven')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--actual',type=Path);p.add_argument('--failed-fixture',type=Path);a=p.parse_args()
    if a.actual:actual(a.actual)
    if a.failed_fixture:failed_fixture(a.failed_fixture)
    unittest.main(argv=['test_desktop_runtime.py'],verbosity=2)
