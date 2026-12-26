"""Real old receipt replay plus deterministic stream/chunk negative controls."""
import hashlib,io,os,subprocess,sys,unittest,zipfile
from pathlib import Path
import idle_stream as stream,idle_oracle as oracle,history
from test_idle import OWNER,fixture
START=b'wineserver: starting (pid=17)\n'
END=b'wineserver: exiting (pid=17)\n'
DOWN=b'wineserver: shutting down\n'
class StreamTests(unittest.TestCase):
    def test_oversized_trace_and_exact_complete_markers(self):
        raw=START+(b'0001: trace request ordinary data\n'*300000)+DOWN+END
        self.assertGreater(len(raw),8*1024**2)
        f=stream.Filter()
        for i in range(0,len(raw),997):f.feed(raw[i:i+997])
        f.finish();selected,r=f.snapshot()
        self.assertEqual(selected,START+DOWN+END)
        self.assertEqual(r['raw_bytes'],len(raw));self.assertEqual(r['raw_sha256'],hashlib.sha256(raw).hexdigest())
        self.assertTrue(r['eof']);self.assertIsNone(r['error']);self.assertLess(r['selected_bytes'],100)
        self.assertEqual(oracle.verdict('foreground_idle45',OWNER,fixture(),0,17,0,selected),'FOREGROUND_IDLE45_EXIT0_VALID_HIVES')
    def test_no_partial_or_prefixed_or_long_marker(self):
        f=stream.Filter();f.feed(b'0001: '+START+START.rstrip(b'\n')+b' trailing\n')
        f.feed(START.rstrip(b'\n')+b'x'*(stream.LINE_CAP+1)+b'\n'+DOWN.rstrip(b'\n'))
        f.finish();selected,r=f.snapshot();self.assertEqual(selected,b'')
        self.assertEqual(r['long_lines_discarded'],1);self.assertEqual(r['complete_lines'],3)
    def test_crash_split_and_long(self):
        f=stream.Filter();crash=history.CRASH.encode()
        f.feed(b'x'*(stream.LINE_CAP+1)+crash[:10]);f.feed(crash[10:]+b'\n')
        self.assertTrue(f.snapshot()[1]['source_sigsegv_message'])
        self.assertEqual(f.snapshot()[0],b'')
    def test_budgets_fail_closed(self):
        f=stream.Filter(raw_cap=10);f.feed(START);f.feed(END);f.finish()
        self.assertEqual(f.snapshot()[1]['error'],'raw stream byte cap exceeded')
        self.assertIsNone(f.snapshot()[1]['raw_sha256'])
        f=stream.Filter();f.feed(START*3000);f.finish()
        self.assertEqual(f.snapshot()[1]['error'],'lifecycle marker budget exceeded')
        self.assertLessEqual(f.snapshot()[1]['selected_bytes'],stream.SELECTED_CAP)
    def test_actual_pipe_drain(self):
        p=subprocess.Popen([sys.executable,'-c',
          'import os;os.write(1,'+repr(START)+');\nfor _ in range(3000):os.write(1,b"q"*4095+b"\\n")\nos.write(1,'+repr(DOWN+END)+')'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,bufsize=0)
        capture=stream.Capture(p.stdout)
        self.assertEqual(p.wait(timeout=10),0);self.assertTrue(capture.join(2))
        selected,r=capture.snapshot()
        self.assertEqual(selected,START+DOWN+END);self.assertTrue(r['eof']);self.assertGreater(r['raw_bytes'],8*1024**2)
    def test_forced_exit_is_not_idle(self):
        f=stream.Filter();f.feed(START+END);f.finish()
        self.assertEqual(oracle.verdict('foreground_idle45',OWNER,fixture(),0,17,0,f.snapshot()[0]),'FOREGROUND_IDLE_TRACE_INCOMPLETE')

def actual(path):
    data=path.read_bytes()
    assert len(data)==706227 and hashlib.sha256(data).hexdigest()=='50157186f5b6ff8ab3f3cbf7628730166c161b462d7261e82335f7b686a1054d'
    with zipfile.ZipFile(io.BytesIO(data)) as outer:
        assert outer.namelist()==['idle-evidence.zip']
        with zipfile.ZipFile(io.BytesIO(outer.read('idle-evidence.zip'))) as z:
            raw=z.read('foreground_idle45/server.log')
            assert len(raw)==8673307 and len(raw)>8*1024**2
            f=stream.Filter()
            for i in range(0,len(raw),stream.CHUNK):f.feed(raw[i:i+stream.CHUNK])
            f.finish();selected,r=f.snapshot()
            assert selected==b'wineserver: starting (pid=3231)\nwineserver: exiting (pid=3231)\n'
            assert r['raw_sha256']=='5c5872e896f832b9da9022b5187f7d10001f1457dbb6febe89528f05eb5029f1' and r['complete_lines']==96337 and not r['source_sigsegv_message']
            import json
            row=json.loads(z.read('foreground_idle45/result.json'))
            assert row['failure']=='unsafe log' and row['forced_cleanup'] and row['aborted_boot_after_freeze']
            assert row['freeze_elapsed']==1.979 and row['foreground_rc_after_cleanup']==0
            old=json.loads(z.read('ordinary/result.json'))
            assert old['status']=='HELD_VALID_AT_BOUND' and old['samples'][-1]['process']['clients']==11
            print('actual old red log rejected by prior cap, exact filtered digest and markers recovered; forced exit not idle')
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--actual',type=Path);a=p.parse_args()
    if a.actual:actual(a.actual)
    unittest.main(argv=['test_idle_stream.py'],verbosity=2)
