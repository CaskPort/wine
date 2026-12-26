#!/usr/bin/env python3
"""Independent lock/process and return-code controls; no Wine product results."""
import importlib.util
import contextlib
import io
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch
import capture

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

    def test_private_audio_scope_and_marker(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            work=root/'audio-fixture.12345678'
            work.mkdir()
            prefix=work/'prefix'
            marker=work/'unknown-server-state'
            marker.touch()
            install=root/'install68'
            server=install/'bin/wineserver'
            server.parent.mkdir(parents=True)
            server.touch()
            log=work/'prefix-quiescence.log'
            good=state()
            with patch.dict(os.environ,RUNNER_TEMP=str(root),WINEPREFIX=str(prefix)):
                with patch.object(q,'command',return_value=0) as cmd:
                    with self.assertRaises(q.Unknown):
                        q.main(install,work,work/'not-prefix',log)
                    with self.assertRaises(q.Unknown):
                        q.main(install,work,prefix,root/'not-private.log')
                    cmd.assert_not_called()
                with patch.object(q,'snapshot',return_value=good), \
                     patch.object(q,'command',side_effect=[1,0]), \
                     patch.object(q.time,'sleep'):
                    self.assertEqual(q.main(install,work,prefix,log),0)
                self.assertFalse(marker.exists())
                self.assertIn('KILL_RC1_POST_QUIESCENT',log.read_text())
                marker.touch()
                with patch.object(q,'snapshot',return_value=good), \
                     patch.object(q,'command',side_effect=[1,1]), \
                     patch.object(q.time,'monotonic',side_effect=[0,10]):
                    with self.assertRaises(q.Unknown): q.main(install,work,prefix,log)
                self.assertTrue(marker.exists())

    def test_lane_deletion_gate(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve()
            work=root/'audio-fixture.12345678';work.mkdir()
            (work/'prefix').mkdir()
            lane=work/'unknown-lane-state';lane.touch()
            server=work/'unknown-server-state';server.touch()
            self.assertFalse(capture.finish_lane(work,root))
            self.assertTrue((work/'prefix').exists())
            lane.unlink()
            self.assertFalse(capture.finish_lane(work,root))
            server.unlink()
            self.assertTrue(capture.finish_lane(work,root))
            self.assertFalse(work.exists())
            wrong=root/'outside-fixture';wrong.mkdir()
            self.assertFalse(capture.finish_lane(wrong,root))
            self.assertTrue(wrong.is_dir())

    def test_unknown_aborts_later_lanes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();(root/'results').mkdir()
            summary=root/'summary.log'
            def unknown(bits,mode,method,root,work,trace):
                (work/'capture.pcm').write_bytes(b'private')
                raise ValueError('cleanup unknown')
            with patch.dict(os.environ,RUNNER_ENVIRONMENT='github-hosted',
                            GITHUB_REPOSITORY='CaskPort/wine',RUNNER_TEMP=str(root),
                            GITHUB_STEP_SUMMARY=str(summary)),patch.object(capture,'capture',side_effect=unknown) as lane:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(capture.main(),1)
                self.assertEqual(lane.call_count,1)
                self.assertEqual(len(list((root/'results').iterdir())),1)
                retained=list(root.glob('audio-fixture.*'))
                self.assertEqual(len(retained),1)
                self.assertTrue((retained[0]/'capture.pcm').is_file())
                self.assertIn('private_work_retained',(root/'results'/'pe0-pacat-close-trivial-audio.log').read_text())

    def test_clean_oracle_red_preserved_but_lanes_continue(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();(root/'results').mkdir()
            summary=root/'summary.log'
            count=0
            def run(bits,mode,method,root,work,trace):
                nonlocal count
                count+=1
                (work/'unknown-lane-state').unlink()
                if count==1: raise ValueError('strict PCM rejection')
            with patch.dict(os.environ,RUNNER_ENVIRONMENT='github-hosted',
                            GITHUB_REPOSITORY='CaskPort/wine',RUNNER_TEMP=str(root),
                            GITHUB_STEP_SUMMARY=str(summary)),patch.object(capture,'capture',side_effect=run):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(capture.main(),1)
                self.assertEqual(count,24)
                self.assertEqual(len(list((root/'results').iterdir())),24)
                self.assertFalse(list(root.glob('audio-fixture.*')))
                self.assertIn('NOT_VERIFIED',(root/'results'/'pe0-pacat-close-trivial-audio.log').read_text())

    def test_edge_inventory_and_original_payload(self):
        trials=capture.trials()
        self.assertEqual(len(trials),24)
        self.assertEqual(len(set(trials)),24)
        for method in ("trivial","auto"):
            for bits in (32,64):
                self.assertEqual({mode for b,mode,m in trials if b==bits and m==method},
                                 {"close","hold","prime"})
            self.assertEqual({mode for b,mode,m in trials if b==0 and m==method},
                             {r+"-"+e for r in ("pacat","fixed","variable") for e in ("close","prime")})
        signal=capture.stimulus().tobytes()
        self.assertEqual(capture.hashlib.sha256(signal).hexdigest(),
                         "8e7bdb4a6187e443f5967b8d3101081ee555d9c23b79c14bf2285b06de63ed6a")
        self.assertEqual(capture.input_payload("close",signal),signal)
        self.assertEqual(capture.input_payload("hold",signal),signal)
        self.assertEqual(capture.input_payload("prime",signal),bytes(4*(48000//5))+signal)
        with self.assertRaises(ValueError): capture.input_payload("guard",signal)

    def test_native_drain_receipt(self):
        good=("NATIVE_EDGE rate_mode=variable input=prime frames=153600 drained=1 "
              "prefill_frames=2000 uncork_ms=2 last_write_ms=3150 drain_wait_ms=50 total_ms=3200")
        self.assertEqual(capture.native_receipt(good,"variable","prime",153600),good)
        for bad in (good.replace("drained=1","drained=0"),good.replace("prefill_frames=2000","prefill_frames=0"),
                    good.replace("last_write_ms=3150","last_write_ms=0"),
                    good.replace("drain_wait_ms=50","drain_wait_ms=51"),
                    good.replace("input=prime","input=close"),good+" extra"):
            with self.assertRaises(ValueError): capture.native_receipt(bad,"variable","prime",153600)

if __name__=='__main__':
    unittest.main()
