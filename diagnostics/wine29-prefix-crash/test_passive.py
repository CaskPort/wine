#!/usr/bin/env python3
import copy,sys,tempfile,unittest
from pathlib import Path
import passive,passive_run

def state(pid=10,start='100',tracer=0,lock='HELD',clients=9,unknown=None):
    return dict(identity=[1,2],lock=lock,owner=pid if lock=='HELD' else None,servers=[dict(pid=pid,start=start,tracer_pid=tracer,staged=True)] if lock=='HELD' else [],clients=clients,unknown=unknown or [])
def hives(yes):
    return {n:dict(present=True,stable=True,header=True,win64=True,size=1,sha256='x') if yes else {'present':False} for n in passive.HIVES}

def run(states,values,crash=lambda t:False,seconds=55):
    ticks=[12.];report=dict(observations=[dict(elapsed=.1,**state())]);saves=[]
    def clock():return ticks[0]
    def sleep(d):ticks[0]+=d
    def save():saves.append(copy.deepcopy(report['passive']['status']))
    status=passive.observe(report,0,12,lambda:states(ticks[0]),lambda:values(ticks[0]),lambda:crash(ticks[0]),save,clock,sleep,seconds)
    return status,report['passive']

class PassiveTests(unittest.TestCase):
    def test_timer_consistent(self):
        s,r=run(lambda t:state(),lambda t:hives(t>=30.2))
        self.assertEqual(s,'VALID_HIVES_WHILE_HELD');self.assertGreaterEqual(r['first_valid']['after_first_lock'],29.5)
        self.assertFalse(r['samples'][0]['valid']);self.assertTrue(r['final']['valid'])
        self.assertEqual(r['boot_owner']['pid'],10);self.assertEqual(r['boot_owner']['tracer_pid'],0)
    def test_free(self):
        for valid,expected in [(True,'NATURAL_FREE_VALID_HIVES'),(False,'NATURAL_FREE_HIVES_MISSING_OR_INVALID')]:
            s,r=run(lambda t: state() if t<12.3 else state(lock='FREE',clients=0),lambda t:hives(valid and t>=12.3))
            self.assertEqual(s,expected)
    def test_crash_replacement_timeout(self):
        self.assertEqual(run(lambda t:state(),lambda t:hives(False),lambda t:t>=12.4)[0],'SOURCE_SIGSEGV_MESSAGE_OBSERVED')
        self.assertEqual(run(lambda t:state(pid=11) if t>=12.4 else state(),lambda t:hives(False))[0],'SERVER_IDENTITY_CHANGED')
        self.assertEqual(run(lambda t:state(tracer=10),lambda t:hives(False))[0],'OWNER_NOT_PROVEN')
        self.assertEqual(run(lambda t:state(lock='FREE',clients=9) if t>=12.4 else state(),lambda t:hives(False))[0],'OWNER_NOT_PROVEN')
        self.assertEqual(run(lambda t:state(),lambda t:hives(False),seconds=.4)[0],'PASSIVE_TIMEOUT')
    def test_actual_hives(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);self.assertFalse(passive.valid(passive.durable_hives(p)))
            for n in passive.HIVES:(p/n).write_text('WINE REGISTRY Version 2\n#arch=win64\n')
            self.assertTrue(passive.valid(passive.durable_hives(p)))
            (p/'system.reg').write_text('WINE REGISTRY Version 2\n#arch=win32\n');self.assertFalse(passive.valid(passive.durable_hives(p)))
            (p/'system.reg').unlink();(p/'system.reg').symlink_to(p/'user.reg')
            with self.assertRaises(OSError):passive.durable_hives(p)
    def test_crash_before_owner(self):
        report={'observations':[]}
        self.assertEqual(passive.observe(report,0,1,lambda:state(),lambda:hives(False),lambda:True,lambda:None),'SOURCE_SIGSEGV_MESSAGE_OBSERVED')

if __name__=='__main__':
    if len(sys.argv)==2:print('AUTHENTIC_PAIR_VERIFIED',passive_run.prior_pair(Path(sys.argv.pop())))
    unittest.main()
