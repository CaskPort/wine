#!/usr/bin/env python3
"""Independent lock/process and return-code controls; no Wine product results."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest import mock

spec=importlib.util.spec_from_file_location('quiesce',Path(__file__).with_name('stage2a-quiesce.py'))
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
                 GITHUB_REPOSITORY_ID='1389904798',GITHUB_REF_NAME='dot/diag-wine68-x11-owner-stage2a',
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

if __name__=='__main__':
    unittest.main()
