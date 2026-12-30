#!/usr/bin/env python3
"""Independent lock/process and return-code controls; no Wine product results."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

spec=importlib.util.spec_from_file_location('quiesce',Path(__file__).with_name('stage2b-quiesce.py'))
q=importlib.util.module_from_spec(spec)
spec.loader.exec_module(q)

def state(lock='FREE',owner=None,active=None,unknown=None,identity=None):
    return dict(lock=lock,owner=owner,active=active or [],unknown=unknown or [],
                identity=[1,2] if identity is None else identity)

class Controls(unittest.TestCase):
    def test_real_lock_owner(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve();prefix=base/'prefix-test';prefix.mkdir()
            uid=os.getuid()
            st=prefix.stat()
            lockdir=base/f'.wine-{uid}'/f'server-{st.st_dev:x}-{st.st_ino:x}'
            self.assertEqual(q.lock_state(prefix,uid,base)['lock'],'ABSENT_LOCK')
            lockdir.mkdir(parents=True);lock=lockdir/'lock';lock.touch()
            self.assertEqual(q.lock_state(prefix,uid,base)['lock'],'FREE')
            child=sp.Popen([sys.executable,'-c',
                'import fcntl,sys;f=open(sys.argv[1],"r+");fcntl.lockf(f,fcntl.LOCK_EX,1);print("READY",flush=True);sys.stdin.read()',
                str(lock)],stdin=sp.PIPE,stdout=sp.PIPE,text=True)
            try:
                self.assertEqual(child.stdout.readline().strip(),'READY')
                row=q.lock_state(prefix,uid,base)
                self.assertEqual(row['lock'],'HELD')
                self.assertEqual(row['owner'],child.pid)
            finally:
                child.stdin.close();child.wait(timeout=5);child.stdout.close()
            self.assertEqual(q.lock_state(prefix,uid,base)['lock'],'FREE')
            lock.unlink();lock.symlink_to(prefix)
            with self.assertRaises(q.Unknown):q.lock_state(prefix,uid,base)
            self.assertEqual(q.lock_state(base/'not-created',uid,base)['lock'],'ABSENT_PREFIX')

    def test_real_prefix_process_discrimination(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();install=root/'install68';install.mkdir()
            prefix=root/'prefix-A';prefix.mkdir()
            fake=install/'wine-preloader';shutil.copy2('/bin/sleep',fake)
            a=sp.Popen([str(fake),'20'],env={**os.environ,'WINEPREFIX':str(prefix)})
            b=sp.Popen([str(fake),'20'],env={**os.environ,'WINEPREFIX':str(root/'prefix-B')})
            try:
                rows=q.process_witness(prefix,install,os.getuid())
                self.assertIn(a.pid,[item['pid'] for item in rows['active']])
                self.assertNotIn(b.pid,[item['pid'] for item in rows['active']])
            finally:
                for child in (a,b):child.terminate();child.wait(timeout=5)

    def test_permission_failure_keeps_observed_process_start(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();install=root/'install68';install.mkdir()
            prefix=root/'prefix-A';prefix.mkdir()
            fake=install/'wine-preloader';shutil.copy2('/bin/sleep',fake)
            child=sp.Popen([str(fake),'20'],env={**os.environ,'WINEPREFIX':str(prefix)})
            try:
                proc=Path('/proc')/str(child.pid)
                _,start=q.proc_identity(proc)
                original=Path.read_bytes
                def denied(path):
                    if path==proc/'environ':raise PermissionError('fixture')
                    return original(path)
                with mock.patch.object(Path,'read_bytes',denied):
                    rows=q.process_witness(prefix,install,os.getuid())
                self.assertIn(dict(pid=child.pid,start=start,reason='Wine-like environment unreadable'),rows['unknown'])
                self.assertNotIn(child.pid,[r['pid'] for r in rows['active']])
            finally:
                child.terminate();child.wait(timeout=5)

    def test_decision_controls(self):
        good=state()
        staged=dict(pid=10,staged=True,role='server')
        live=state('HELD',10,[staged])
        self.assertTrue(q.decision(good,1,0,[good,good]))
        self.assertTrue(q.decision(live,0,0,[good,good]))
        # A server can exit between lock-owner observation and kill request.
        self.assertTrue(q.decision(live,1,0,[good,good]))
        for pre,k,w,post in [
            (good,2,0,[good,good]),(good,124,0,[good,good]),
            (good,1,1,[good,good]),(good,1,0,[good]),
            (good,1,0,[good,live]),(good,1,0,[live,good]),
            (good,1,0,[good,state(identity=[3,4])]),
            (good,1,0,[good,state(unknown=[{'pid':99}])]),
            (good,1,0,[good,state(active=[staged])]),
            (state('HELD',99,[]),1,0,[good,good]),
            (state('HELD',10,[dict(staged,staged=False)]),0,0,[good,good]),
            (state('HELD',10,[dict(staged,role='client')]),0,0,[good,good]),
        ]:
            with self.subTest(pre=pre,k=k,w=w,post=post):
                self.assertFalse(q.decision(pre,k,w,post))

    def scope_fixture(self,root):
        install=root/'install68';(install/'bin').mkdir(parents=True)
        (install/'bin/wineserver').write_text('fixture')
        work=root/'xorg-32-fanout'/'probe';work.mkdir(parents=True)
        prefix=work/'pfx';prefix.mkdir()
        marker=work/'unknown-server-state';marker.write_text('PRIVATE_XORG_WINE_SERVER_SCOPE\n')
        env=dict(RUNNER_TEMP=str(root),RUNNER_ENVIRONMENT='github-hosted',GITHUB_REPOSITORY='CaskPort/wine',
                 GITHUB_REPOSITORY_ID='1389904798',GITHUB_REF_NAME='dot/diag-wine68-x11-owner-product-replay',
                 GITHUB_EVENT_NAME='push',GITHUB_RUN_ATTEMPT='1',WINEPREFIX=str(prefix))
        return install,work,prefix,marker,work/'cleanup.log',env

    def test_exact_scope_and_evidence_controls(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();install,work,prefix,marker,log,env=self.scope_fixture(root)
            with mock.patch.dict(os.environ,env,clear=True):
                server,m=q.validate_scope(install,work,prefix,log)
                self.assertEqual((server,m),(install/'bin/wineserver',marker))
                for key in ('RUNNER_ENVIRONMENT','GITHUB_REPOSITORY','GITHUB_REPOSITORY_ID','GITHUB_REF_NAME','GITHUB_EVENT_NAME','GITHUB_RUN_ATTEMPT','WINEPREFIX'):
                    with self.subTest(key=key),mock.patch.dict(os.environ,{key:'wrong'}):
                        with self.assertRaises(q.Unknown):q.validate_scope(install,work,prefix,log)
                for wrong in (work/'foreign-prefix',root/'outside'):
                    with self.assertRaises(q.Unknown):q.validate_scope(install,work,wrong,log)
                with self.assertRaises(q.Unknown):q.validate_scope(install,work,prefix,work/'Xauthority')
                with self.assertRaises(q.Unknown):q.validate_scope(install,work,prefix,root/'cleanup.log')
                marker.write_text('invalid')
                with self.assertRaises(q.Unknown):q.validate_scope(install,work,prefix,log)
                marker.unlink();marker.symlink_to(prefix)
                with self.assertRaises(q.Unknown):q.validate_scope(install,work,prefix,log)
                marker.unlink();marker.write_text('PRIVATE_XORG_WINE_SERVER_SCOPE\n')
                log.symlink_to(prefix)
                with self.assertRaises(q.Unknown):q.validate_scope(install,work,prefix,log)

    def test_marker_release_requires_two_independent_observations(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();install,work,prefix,marker,log,env=self.scope_fixture(root)
            good=state()
            with mock.patch.dict(os.environ,env,clear=True),mock.patch.object(q,'snapshot',side_effect=[good,good,good]) as scan,\
                 mock.patch.object(q,'command',side_effect=[0,0]) as cmd,mock.patch.object(q.time,'sleep'):
                self.assertEqual(q.main(install,work,prefix,log),0)
                self.assertEqual(scan.call_count,3);self.assertEqual(cmd.call_count,2)
                self.assertFalse(marker.exists())
            self.assertEqual(log.read_text().count('"event": "after"'),2)
            self.assertIn('PRIVATE_SERVER_QUIESCED',log.read_text())
            self.assertTrue(prefix.exists(),'quiesce helper never deletes prefix')

    def test_unknown_before_and_after_are_not_released(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();install,work,prefix,marker,log,env=self.scope_fixture(root)
            bad=state('HELD',99,[])
            with mock.patch.dict(os.environ,env,clear=True),mock.patch.object(q,'snapshot',return_value=bad),\
                 mock.patch.object(q,'command') as cmd:
                with self.assertRaises(q.Unknown):q.main(install,work,prefix,log)
                cmd.assert_not_called();self.assertTrue(marker.exists())
            good=state()
            with mock.patch.dict(os.environ,env,clear=True),mock.patch.object(q,'snapshot',side_effect=[good,bad]),\
                 mock.patch.object(q,'command',side_effect=[0,0]),mock.patch.object(q.time,'monotonic',side_effect=[0,6]):
                with self.assertRaises(q.Unknown):q.main(install,work,prefix,log)
                self.assertTrue(marker.exists());self.assertTrue(prefix.exists())

    def recovery_rows(self):
        server=dict(pid=10,start='100',role='server',staged=True)
        unresolved=dict(pid=20,start='200',reason='Wine-like environment unreadable')
        return state('HELD',10,[server],[unresolved]),state('HELD',10,[server])

    def test_passive_reobserve_requires_two_clear_scans_and_pinned_owner(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();install,work,prefix,marker,log,env=self.scope_fixture(root)
            first,clear=self.recovery_rows()
            self.assertFalse(q.safe_to_signal(first))
            scans=[first,clear,clear,state(),state()]
            with mock.patch.dict(os.environ,env,clear=True),mock.patch.object(q,'command',side_effect=[0,0]) as cmd,\
                 mock.patch.object(q,'tracked_process',return_value='EXITED'),mock.patch.object(q.time,'sleep'),\
                 mock.patch.object(q,'snapshot') as scan:
                def next_row(*args):
                    if len(scans)>2:cmd.assert_not_called()
                    return scans.pop(0)
                scan.side_effect=next_row
                self.assertEqual(q.main(install,work,prefix,log),0)
                self.assertEqual(scan.call_count,5);self.assertEqual(cmd.call_count,2)
                self.assertFalse(marker.exists());self.assertTrue(prefix.exists())
            self.assertIn('PASSIVE_REOBSERVATION_ADMITTED',log.read_text())
            self.assertIn('"resolution": "EXITED"',log.read_text())

    def test_passive_reobserve_accepts_same_live_identity_only_when_scoped(self):
        first,clear=self.recovery_rows()
        admitted=dict(clear,active=clear['active']+[dict(pid=20,start='200',role='client',staged=True)])
        with mock.patch.object(q,'snapshot',side_effect=[admitted,admitted]),\
             mock.patch.object(q,'record'),mock.patch.object(q.time,'sleep'),\
             mock.patch.object(q,'tracked_process',return_value='LIVE'):
            self.assertEqual(q.reobserve_before(None,None,None,None,first),admitted)

    def test_passive_reobserve_fail_closed(self):
        first,clear=self.recovery_rows()
        denied=[
            ('permanent unknown',first,'LIVE'),
            ('prefix changed',dict(clear,identity=[3,4]),'EXITED'),
            ('lock owner changed',dict(clear,owner=11),'EXITED'),
            ('owner start changed',dict(clear,active=[dict(clear['active'][0],start='999')]),'EXITED'),
            ('foreign target',dict(clear,active=clear['active']+[dict(pid=20,start='200',role='client',staged=False)]),'LIVE'),
            ('reused unknown',dict(clear,active=clear['active']+[dict(pid=20,start='999',role='client',staged=True)]),'LIVE'),
            ('missing from scan but still live',clear,'LIVE'),
            ('unknown with no identity',dict(clear,unknown=[dict(pid=20,reason='Wine-like environment unreadable')]),'LIVE'),
            ('nontransient unknown',dict(clear,unknown=[dict(pid=20,start='200',reason='PID reused during observation')]),'LIVE'),
        ]
        for label,next_row,pid_state in denied:
            with self.subTest(label=label),tempfile.TemporaryDirectory() as d:
                root=Path(d).resolve();install,work,prefix,marker,log,env=self.scope_fixture(root)
                with mock.patch.dict(os.environ,env,clear=True),mock.patch.object(q,'snapshot',side_effect=[first]+[next_row]*25),\
                     mock.patch.object(q,'tracked_process',return_value=pid_state),mock.patch.object(q.time,'sleep'),\
                     mock.patch.object(q,'command') as cmd:
                    with self.assertRaises(q.Unknown):q.main(install,work,prefix,log)
                    cmd.assert_not_called();self.assertTrue(marker.exists());self.assertTrue(prefix.exists())

    def test_no_signal_until_current_unknown_resolves(self):
        first,clear=self.recovery_rows()
        scoped=dict(clear,active=clear['active']+[dict(pid=20,start='200',role='client',staged=True)])
        with mock.patch.object(q,'snapshot',side_effect=[scoped,first,clear,clear]) as scan,\
             mock.patch.object(q,'record'),mock.patch.object(q.time,'sleep'),\
             mock.patch.object(q,'tracked_process',side_effect=['LIVE','LIVE','EXITED','EXITED']):
            self.assertEqual(q.reobserve_before(None,None,None,None,first),clear)
            self.assertEqual(scan.call_count,4)

    def test_exited_pid_reappearance_fails_closed(self):
        first,clear=self.recovery_rows()
        with mock.patch.object(q,'snapshot',side_effect=[clear,first]),\
             mock.patch.object(q,'record'),mock.patch.object(q.time,'sleep'),\
             mock.patch.object(q,'tracked_process',side_effect=['EXITED','LIVE']):
            with self.assertRaises(q.Unknown):q.reobserve_before(None,None,None,None,first)

    def test_tracked_real_identity_and_exit(self):
        child=sp.Popen(['/bin/sleep','20'])
        try:
            _,start=q.proc_identity(Path('/proc')/str(child.pid))
            self.assertEqual(q.tracked_process(child.pid,start),'LIVE')
            with self.assertRaises(q.Unknown):q.tracked_process(child.pid,str(int(start)+1))
        finally:
            child.terminate();child.wait(timeout=5)
        self.assertEqual(q.tracked_process(child.pid,start),'EXITED')

    def test_absent_prefix_twice_no_signal(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();install,work,prefix,marker,log,env=self.scope_fixture(root)
            prefix.rmdir();absent=dict(state('ABSENT_PREFIX'),identity=None)
            busy=dict(absent,active=[dict(pid=10,role='server',staged=True)])
            with mock.patch.dict(os.environ,env,clear=True),mock.patch.object(q,'snapshot',return_value=busy),mock.patch.object(q,'command') as cmd:
                with self.assertRaises(q.Unknown):q.main(install,work,prefix,log)
                cmd.assert_not_called();self.assertTrue(marker.exists())
            with mock.patch.dict(os.environ,env,clear=True),mock.patch.object(q,'snapshot',side_effect=[absent,absent]) as scan,\
                 mock.patch.object(q,'command') as cmd,mock.patch.object(q.time,'sleep'):
                self.assertEqual(q.main(install,work,prefix,log),0)
                self.assertEqual(scan.call_count,2);cmd.assert_not_called();self.assertFalse(marker.exists())
            self.assertIn('NO_PREFIX_NO_SIGNAL',log.read_text())

def actual(path,old_path):
    raw=path.read_bytes()
    assert len(raw)==16463 and hashlib.sha256(raw).hexdigest()==(
        'fddef47ba2af048ccdde988dd1c58ea5da5b9e7827f6b6d62bf148ab8223fafd')
    old_bytes=old_path.read_bytes()
    assert hashlib.sha1(b'blob '+str(len(old_bytes)).encode()+b'\0'+old_bytes).hexdigest()==(
        '69f6e011781c8d8aef2365e6b4932695c3688e2f')
    old_spec=importlib.util.spec_from_file_location('old_quiesce',old_path)
    old=importlib.util.module_from_spec(old_spec);old_spec.loader.exec_module(old)
    with zipfile.ZipFile(path) as z:
        records=[json.loads(line.removeprefix('QUIESCE ')) for line in
                 z.read('32-motion/bootstrap-cleanup.log').decode().splitlines()]
        first,verdict=records
        assert first['identity']==[66305,4755541] and first['lock']=='HELD' and first['owner']==3472
        assert first['unknown']==[dict(pid=3515,reason='Wine-like environment unreadable')]
        assert verdict==dict(event='verdict',status='UNKNOWN',reason='lock owner or process identity unknown; no signal sent')
        assert z.read('verdicts.txt').decode()==('32 motion 1\n32 PRIVATE_SERVER_UNKNOWN_STOP\n'
            '64 motion NOT_RUN_PRIVATE_STATE_UNKNOWN\nSTAGE2B_RUNTIME_NOT_PROVEN\n')
        assert z.read('32-motion/native-preflight-witness.txt').decode().endswith('NATIVE_MANAGED_PREFLIGHT_PASS\n')
        assert not any(n.endswith('NATIVE-motion.log') or n.startswith('64-motion/') for n in z.namelist())
    assert not old.safe_to_signal(first) and not q.safe_to_signal(first)
    # Historical artifact has no start receipt. New code must not retrospectively
    # admit it or infer an exited PID. A real new scan is required.
    with mock.patch.object(q,'snapshot') as scan:
        try:q.reobserve_before(None,None,None,None,first)
        except q.Unknown as e:assert 'unidentified' in str(e)
        else:raise AssertionError('accepted unidentified historic PID')
        scan.assert_not_called()
    print('STAGE2B_ACTUAL_OLD_RED_PRESERVED no product delivery, no signal, no PE64; historic PID start unavailable')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--actual',type=Path);p.add_argument('--old-source',type=Path)
    a=p.parse_args();assert bool(a.actual)==bool(a.old_source)
    if a.actual:actual(a.actual,a.old_source)
    unittest.main(argv=['test-stage2b-quiesce.py'])
