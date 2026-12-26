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

spec=importlib.util.spec_from_file_location('quiesce',Path(__file__).with_name('quiesce.py'))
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

if __name__=='__main__':
    unittest.main()
