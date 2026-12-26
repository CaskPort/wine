#!/usr/bin/env python3
import tempfile,unittest,json,sys,os,fcntl,subprocess
from pathlib import Path
import trace,history,process
SERVER='/tmp/ci/install/bin/wineserver'

def fixture(root,signal='SEGV_MAPERR',server=SERVER,terminal='SIGABRT'):
    rows={10:['1.000000 execve("/tmp/ci/install/bin/wine", ["wine"], 0x0) = 0','1.100000 clone(child_stack=NULL, flags=SIGCHLD) = 11','2.000000 +++ exited with 0 +++'],
        11:[f'1.200000 execve("{server}", ["wineserver"], 0x0) = 0','1.300000 clone(child_stack=NULL, flags=SIGCHLD <unfinished ...>','1.340000 <... clone resumed>) = 12','1.400000 +++ exited with 0 +++'],
        12:[f'1.330000 --- SIGSEGV {{si_signo=SIGSEGV, si_code={signal}, si_addr=0x0}} ---','1.350000 --- SIGABRT {si_signo=SIGABRT, si_code=SI_TKILL, si_pid=12, si_uid=1001} ---',f'1.360000 +++ killed by {terminal} +++']}
    for pid,lines in rows.items():(root/f'trace.{pid}').write_text('\n'.join(lines)+'\n')

class Test(unittest.TestCase):
    def test_real_format(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);fixture(p);r=trace.classify(trace.read(p),{SERVER},10,0)
            self.assertEqual(r['status'],'SERVER_FAULT_WITH_TERMINAL_SIGNAL');self.assertEqual(r['faults'][0]['pid'],12)
            self.assertEqual(r['faults'][0]['origin'],11);self.assertEqual(r['faults'][0]['terminal'],'SIGABRT')
            self.assertEqual(r['faults'][0]['si_addr'],'0x0');self.assertTrue(r['faults'][0]['kernel_fault'])
            self.assertTrue(trace.owner_matches(r,[dict(lock='HELD',owner=12,servers=[dict(pid=12,start='100',staged=True)],elapsed=.2,wall_epoch=1.32)]))
            for obs in [dict(lock='FREE',owner=12,servers=[dict(pid=12,start='100',staged=True)],elapsed=.2,wall_epoch=1.32),dict(lock='HELD',owner=13,servers=[dict(pid=12,start='100',staged=True)],elapsed=.2,wall_epoch=1.32),dict(lock='HELD',owner=12,servers=[dict(pid=12,start='100',staged=False)],elapsed=.2,wall_epoch=1.32)]:
                self.assertFalse(trace.owner_matches(r,[obs]))
            self.assertFalse(trace.owner_matches(r,[dict(lock='HELD',owner=12,servers=[dict(pid=12,start='100',staged=True)],elapsed=.4,wall_epoch=1.4)]))
    def test_negative(self):
        for kw in [dict(signal='SI_USER'),dict(terminal='SIGTERM')]:
            with tempfile.TemporaryDirectory() as d:
                p=Path(d);fixture(p,**kw);r=trace.classify(trace.read(p),{SERVER},10,0)
                self.assertEqual(r['status'],'SERVER_FAULT_NOT_PROVEN')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);fixture(p,server='/usr/bin/wineserver')
            with self.assertRaisesRegex(RuntimeError,'no staged server'):trace.classify(trace.read(p),{SERVER},10,0)
            fixture(p)
            with self.assertRaisesRegex(RuntimeError,'receipt mismatch'):trace.classify(trace.read(p),{SERVER},10,1)
    def test_exec_identity_reset(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);fixture(p);f=p/'trace.12';f.write_text('1.320000 execve("/usr/bin/other", ["other"], 0x0) = 0\n'+f.read_text())
            self.assertEqual(trace.classify(trace.read(p),{SERVER},10,0)['status'],'SERVER_FAULT_NOT_PROVEN')
    def test_staged_canonical_path(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);install=root/'install';(install/'lib/wine').mkdir(parents=True);(install/'bin').mkdir()
            server=install/'bin/wineserver';server.write_text('staged binary')
            raw=str(install/'lib/wine/../../bin/wineserver');resolve=trace.staged_resolver(install,server)
            self.assertEqual(resolve(raw),str(server))
            self.assertIsNone(resolve('wineserver'))
            foreign=root/'wineserver';foreign.write_text('foreign binary')
            self.assertIsNone(resolve(str(foreign)))
            (install/'bin/escape').symlink_to(foreign)
            self.assertIsNone(resolve(str(install/'bin/escape')))
            self.assertIsNone(resolve(str(install/'lib/../../wineserver')))
            fixture(root,server=raw)
            events=trace.read(root);r=trace.classify(events,{str(server)},10,0,resolve)
            self.assertEqual(r['status'],'SERVER_FAULT_WITH_TERMINAL_SIGNAL')
            rec=trace.diagnostic_receipt(events,resolve,10,{12})
            self.assertEqual(rec['verified_exec_count'],1);self.assertEqual(rec['server_like_exec'][0]['path'],raw)
            self.assertEqual(rec['server_like_exec'][0]['verified_server'],str(server))
            self.assertTrue(any(e['pid']==12 and e['event']=='signal' for e in rec['related_events']))
            # Successful execveat with absolute path and explicit AT_FDCWD;
            # descriptor-relative exec is deliberately not guessed.
            f=root/'trace.11';f.write_text(f.read_text().replace('execve("','execveat(AT_FDCWD, "').replace('0x0) = 0','0x0, 0) = 0'))
            self.assertEqual(trace.classify(trace.read(root),{str(server)},10,0,resolve)['status'],'SERVER_FAULT_WITH_TERMINAL_SIGNAL')
    def test_red_receipt_retains_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);fixture(p,server='/usr/bin/wineserver')
            f=p/'trace.11';f.write_text('1.100000 execve("/missing/wineserver", ["private-argument"], 0x0) = -1 ENOENT (No such file or directory)\n'+f.read_text())
            evidence={};events=trace.read(p,evidence);rec=trace.diagnostic_receipt(events,lambda _:None,10,{12})
            self.assertEqual(evidence['unparsed_exec_count'],1)
            self.assertEqual(evidence['unparsed_exec'][0]['path'],'/missing/wineserver')
            self.assertNotIn('private-argument',json.dumps(evidence))
            self.assertEqual(rec['verified_exec_count'],0);self.assertEqual(rec['server_like_exec'][0]['path'],'/usr/bin/wineserver')
            with self.assertRaisesRegex(RuntimeError,'no staged server'):trace.classify(events,{SERVER},10,0)
    def test_actual_kernel_lock_owner(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'lock';path.touch()
            child=subprocess.Popen([sys.executable,'-c','import fcntl,sys; f=open(sys.argv[1],"r+"); fcntl.lockf(f,fcntl.LOCK_EX,1); print("READY",flush=True); sys.stdin.readline()',str(path)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(),'READY')
                with path.open('r+') as f:self.assertEqual(process.lock_owner(f.fileno()),child.pid)
            finally:
                child.communicate('stop\n',timeout=5)
            with path.open('r+') as f:self.assertIsNone(process.lock_owner(f.fileno()))
    def test_bad_link(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);(p/'trace.2').symlink_to('/dev/null')
            with self.assertRaises(RuntimeError):trace.read(p)

if __name__=='__main__':
    if len(sys.argv)==2:
        result=history.verify(Path(sys.argv.pop()));print('AUTHENTIC_HISTORICAL_RED_AND_SIGSEGV_MESSAGES_VERIFIED',json.dumps(result,sort_keys=True))
    unittest.main()
