#!/usr/bin/env python3
import copy,sys,unittest
from pathlib import Path
import durable_oracle as o,passive,history,passive_run

H={n:dict(present=True,stable=True,header=True,win64=True,size=1,sha256='x') for n in history.HIVES}
OWNER=dict(pid=10,start='100',prefix=[1,2],tracer_pid=0)
HELD=dict(identity=[1,2],lock='HELD',owner=10,servers=[dict(pid=10,start='100',staged=True,tracer_pid=0)],clients=9,unknown=[])
FREE=dict(identity=[1,2],lock='FREE',owner=None,servers=[],clients=0,unknown=[])
MISSING={n:dict(present=False) for n in history.HIVES}

def lane(route):
    want=['boot','probe-32','probe-64','HKLM','HKCU','HKU-default']+([] if route=='NATURAL_FREE_BEFORE_REQUEST' else ['session-end'])
    row=dict(explicit_flush=False,snapshot_quiescent=True,snapshot_hives_valid=True,cleanup_proven=True,source_sigsegv_message=False,capture_route=route,
        passive=dict(boot_owner=OWNER),snapshot_state=[FREE,FREE],final_hives=H,commands=[dict(label=x,rc=0) for x in want],forced_cleanup=route in o.FORCED,natural_release=route in o.NATURAL)
    row['durable_gate_status']='NATURAL_FREE_VALID_HIVES' if route=='NATURAL_FREE_BEFORE_REQUEST' else 'VALID_HIVES_WHILE_HELD'
    if route=='NATURAL_FREE_AFTER_SESSION_END':row['shutdown_samples']=[dict(status='FREE_VALID',process=FREE,hives=H)]*2
    if route in o.FORCED:row.update(forced_cleanup_kill_rc=0,shutdown_samples=[dict(status='HELD_VALID_AFTER_SESSION_END',process=HELD,hives=H)],pre_forced_hives=H)
    return copy.deepcopy(row)

class Tests(unittest.TestCase):
    def test_natural_and_forced(self):
        for r in o.NATURAL:self.assertEqual(o.route_scope(lane(r),lane(r)),'NATURAL_RELEASE_REPORT_ONLY')
        r='FORCED_AFTER_DURABLE_HELD';self.assertEqual(o.route_scope(lane(r),lane(r)),'FORCED_AFTER_DURABLE_REPORT_ONLY_NOT_NATURAL')
        self.assertEqual(o.route_scope(lane(r),lane('NATURAL_FREE_AFTER_SESSION_END')),'MIXED_ROUTES_NOT_COMPARED')
        self.assertEqual(o.route_scope(lane('NATURAL_FREE_BEFORE_REQUEST'),lane('NATURAL_FREE_AFTER_SESSION_END')),'MIXED_ROUTES_NOT_COMPARED')
    def test_receipt_negatives(self):
        for key,bad in [('explicit_flush',True),('snapshot_quiescent',False),('cleanup_proven',False),('source_sigsegv_message',True),('forced_cleanup',True),('snapshot_state',[HELD,FREE]),('shutdown_samples',[dict(status='FREE_VALID',process=FREE,hives=H)]),('durable_gate_status','PASSIVE_TIMEOUT')]:
            a=lane('NATURAL_FREE_AFTER_SESSION_END');a[key]=bad
            with self.subTest(key=key),self.assertRaises(RuntimeError):o.route_scope(a,lane('NATURAL_FREE_AFTER_SESSION_END'))
        a=lane('FORCED_AFTER_DURABLE_HELD');a['pre_forced_hives']=MISSING
        with self.assertRaises(RuntimeError):o.route_scope(a,lane('FORCED_AFTER_DURABLE_HELD'))
        a=lane('NATURAL_FREE_AFTER_SESSION_END');a['commands'].append(dict(label='flush',rc=0))
        with self.assertRaises(RuntimeError):o.route_scope(a,lane('NATURAL_FREE_AFTER_SESSION_END'))
    def test_shutdown_status(self):
        self.assertEqual(o.shutdown_state(OWNER,HELD,H,False),'WAITING_HELD')
        self.assertEqual(o.shutdown_state(OWNER,HELD,H,False,True),'HELD_VALID_AFTER_SESSION_END')
        self.assertEqual(o.shutdown_state(OWNER,HELD,MISSING,False,True),'SHUTDOWN_WAIT_TIMEOUT_HIVES_INVALID')
        self.assertEqual(o.shutdown_state(OWNER,FREE,H,False),'FREE_VALID')
        self.assertEqual(o.shutdown_state(OWNER,FREE,MISSING,False),'FREE_MISSING')
        self.assertEqual(o.shutdown_state(OWNER,FREE,H,True),'SOURCE_SIGSEGV_MESSAGE_OBSERVED')
        for bad in ({**HELD,'unknown':[1]},{**HELD,'owner':11},{**FREE,'clients':1}):self.assertEqual(o.shutdown_state(OWNER,bad,H,False),'OWNER_NOT_PROVEN')
    def test_session_args(self):self.assertEqual(o.SESSION_END_ARGS,('wineboot.exe','--end-session','--shutdown'))

def source_check(boot,shutdown):
    o.req('if (!shutdown_close_windows( force )) return 1;' in boot and 'if (kill) kill_processes( shutdown );' in boot and 'if (shutdown) return 0;' in boot,'session-end dispatch changed')
    q=shutdown.split('static DWORD_PTR send_end_session_messages',1)[1].split('BOOL shutdown_close_windows',1)[0]
    o.req(q.index('WM_QUERYENDSESSION')<q.index('WM_ENDSESSION')<q.index('TerminateProcess( handle, 0 )'),'session-end process termination scope changed')
    o.req('/* forcibly kill all processes without any cleanup */' in shutdown,'blanket kill semantics changed')
    o.req(o.SESSION_END_ARGS==('wineboot.exe','--end-session','--shutdown'),'session request contains forced flags')

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--source':
        root=Path(sys.argv[2]);sys.argv=sys.argv[:1]
        b=(root/'programs/wineboot/wineboot.c').read_text();s=(root/'programs/wineboot/shutdown.c').read_text();source_check(b,s)
        for x,y in [(b.replace('if (kill) kill_processes( shutdown );','kill_processes( shutdown );'),s),(b,s.replace('TerminateProcess( handle, 0 )','OTHER( handle, 0 )'))]:
            try:source_check(x,y)
            except (RuntimeError,ValueError):pass
            else:raise AssertionError('source mutation accepted')
        print('SESSION_END_SOURCE_SCOPE_PASS two negative controls')
    if len(sys.argv)==4:
        h,p,z=map(Path,sys.argv[1:]);sys.argv=sys.argv[:1]
        history.verify(h);passive_run.prior_pair(p);row,r=o.prior_passive(z)
        print('AUTHENTIC_HISTORICAL_PAIR_PASSIVE_VERIFIED',r['first_valid_elapsed'])
        for mutate in (lambda x:x['passive']['samples'][1]['process']['servers'][0].update(tracer_pid=99),lambda x:x['passive']['first_valid']['hives']['system.reg'].update(sha256='bad'),lambda x:x['passive']['samples'][-1].update(source_sigsegv_message=True),lambda x:x.update(explicit_flush=True),lambda x:x.update(status='NATURAL_FREE_VALID_HIVES')):
            bad=copy.deepcopy(row);mutate(bad)
            try:o.verify_passive(bad)
            except RuntimeError:pass
            else:raise AssertionError('mutated actual passive accepted')
        try:o.route_scope(row,row)
        except RuntimeError:pass
        else:raise AssertionError('prior held-valid observation mislabeled natural comparison')
        print('ACTUAL_RECEIPT_MUTATIONS_REJECTED 6')
    unittest.main()
