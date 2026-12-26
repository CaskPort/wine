#!/usr/bin/env python3
import copy,sys,unittest,subprocess
from pathlib import Path
import pair,history,process

def row(mode):
    h={n:dict(present=True,header=True,win64=True) for n in history.HIVES}
    pid=40 if mode else 30;launcher=20
    r=dict(arch='WOW64',source_merge=pair.OLD_MERGE,source_run=pair.OLD_RUN,archive_sha256='a'*64,prefix_path='/tmp/case/prefix',environment_sha256='b'*64,wine_sha256='c'*64,server_sha256='d'*64,boot_wrapper_sha256='e'*64,core_limit=[0,0],traced=mode,pair_mode=True,cleanup_proven=True,post_direct_elapsed_seconds=5.01,direct_elapsed_seconds=20,launcher_pid=launcher,
      observations=[dict(lock='HELD',owner=pid,servers=[dict(pid=pid,start='100',staged=True,tracer_pid=launcher if mode else 0)],unknown=[])],direct_receipt=dict(pid=21,rc=0),source_sigsegv_message=False,boot_at_direct_exit_hives=h,pre_cleanup_hives=h)
    if mode:r.update(trace=dict(direct_client_pid=21,direct_client_exit=0,events=[dict(event='exec',pid=39),dict(event='spawn',value=dict(child=pid))],faults=[]),trace_receipt=dict(verified_exec_count=1))
    else:r['direct_wrapper_terminal']=0
    return r

class PairTests(unittest.TestCase):
    def test_observation(self):
        a,b=row(False),row(True);self.assertEqual(pair.compare(a,b)['status'],'SAME_OBSERVED_OUTCOME')
        a['source_sigsegv_message']=True;a['pre_cleanup_hives']={n:dict(present=False) for n in history.HIVES}
        r=pair.compare(a,b);self.assertEqual(r['status'],'OBSERVED_TRACE_TOGGLE_DIFFERENCE');self.assertIn('source_sigsegv_message',r['differences'])
    def test_mismatch(self):
        for key,val in [('environment_sha256','x'),('prefix_path','/tmp/other'),('boot_wrapper_sha256','x'),('core_limit',[1,1]),('archive_sha256','x'),('cleanup_proven',False),('post_direct_elapsed_seconds',7),('direct_wrapper_terminal',1),('direct_elapsed_seconds',181)]:
            a,b=row(False),row(True);a[key]=val
            with self.subTest(key=key),self.assertRaises(RuntimeError):pair.compare(a,b)
    def test_actual_untraced_kernel_identity(self):
        child=subprocess.Popen([sys.executable,'-c','import sys; print("READY",flush=True); sys.stdin.readline()'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        try:
            self.assertEqual(child.stdout.readline().strip(),'READY')
            self.assertEqual(process.proc_tracer_pid(Path('/proc')/str(child.pid)),0)
        finally:child.communicate('stop\n',timeout=5)
    def test_tracer_identity(self):
        for mode,bad in [(False,20),(True,0),(True,99)]:
            a,b=row(False),row(True);(b if mode else a)['observations'][0]['servers'][0]['tracer_pid']=bad
            with self.assertRaises(RuntimeError):pair.compare(a,b)
        a,b=row(False),row(True);b['trace']['events'][1]['value']['child']=41
        with self.assertRaises(RuntimeError):pair.compare(a,b)
        a,b=row(False),row(True);a['observations'][0]['owner']=31
        with self.assertRaises(RuntimeError):pair.compare(a,b)

if __name__=='__main__':
    if len(sys.argv)==2:print('AUTHENTIC_V2_RED_VERIFIED',pair.historical_v2(Path(sys.argv.pop())))
    unittest.main()
