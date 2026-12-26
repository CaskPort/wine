"""Synthetic oracle controls, actual old trace parser and exact fixture source checks."""
import argparse,copy,hashlib,io,json,unittest,zipfile
from pathlib import Path
import desktop_trace as t,desktop_oracle as o,desktop_archive as admission
def fixture(mode='default',exit=True):
    r=dict(child_win=20,owner_win=10,child_host=200,owner_host=100,
           owner_alive_when_child_ready=True,child_alive_when_ready=True,same_owner_before_child_exit=True,same_server=True,
           child_exit_proven=True,external_close_or_kill=False,owner_exit_elapsed=11 if exit else None,
           child_exit_elapsed=10,owner_still_alive_at_bound=not exit,observed_after_child_exit=8,owner_rc=0)
    e=[['map',10,11,100],['map',20,21,200]]
    if mode!='default':
        e.append(['set_timeout',21,'+2.5000000' if mode=='explicit2500' else '0'])
        r['owner_exit_elapsed']=12.5 if mode=='explicit2500' else 10.1
    e.extend([['self_exit',21,'ffffffff',0],['died',20]])
    if exit:e.extend([['self_exit',11,'ffffffff',0],['died',10]])
    return r,e
class Oracle(unittest.TestCase):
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
        for k,v in [('external_close_or_kill',True),('owner_rc',1),('owner_exit_elapsed',10),('owner_host',201)]:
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
        raw=b'DESKTOP_READY default dot-default 20 10 111 222 0\nDESKTOP_DONE 20\n'
        self.assertEqual(o.receipt(raw,'default','dot-default',True)['owner_win'],10)
        for x in (raw.replace(b'20 10',b'20 20'),raw.replace(b'111 222',b'111 111'),raw.replace(b'DONE 20',b'DONE 21'),raw+b'CHILD_FAIL foo\n'):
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
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--actual',type=Path);a=p.parse_args()
    if a.actual:actual(a.actual)
    unittest.main(argv=['test_desktop_runtime.py'],verbosity=2)
