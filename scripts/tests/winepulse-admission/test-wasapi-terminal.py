"""Strict same payload and stop-gate prerequisite/cleanup controls."""
import contextlib,io,os,tempfile,unittest,hashlib
from pathlib import Path
from unittest.mock import patch
import wasapi_terminal as t

class Controls(unittest.TestCase):
    def test_stimulus_and_alignment(self):
        a=t.signal(144000,11);z=bytes(9600*4)
        self.assertEqual(hashlib.sha256(a).hexdigest(),"3b7f1224f2f4077f43293ae63fb332cb710437eea9bcdffe80223c1863e4a453")
        t.alignment(z+a+z,a,[])
        for bad in (z+a[:-960*4]+z,z+a[240*4:]+z,z+a+z+a[:4],z+a[:400]+z+a[400:]):
            with self.assertRaises(ValueError):t.alignment(bad,a,[])
    def test_matched_native_prerequisites_and_cleanup(self):
        self.assertEqual(t.NATIVE,("reference","force-prewarm"))
        self.assertEqual(t.PE,((32,"immediate"),(32,"monitor-hold"),(64,"immediate"),(64,"monitor-hold")))
        for failure in ("none","reference","force-prewarm","unknown"):
            with tempfile.TemporaryDirectory() as d:
                root=Path(d).resolve();(root/"results").mkdir();calls=[]
                def run(bits,mode,root,work,trace):
                    calls.append((bits,mode))
                    if failure!="unknown":(work/"unknown-lane-state").unlink()
                    if not bits and failure in (mode,"unknown"):raise ValueError("test failure")
                with patch.dict(os.environ,RUNNER_ENVIRONMENT="github-hosted",GITHUB_REPOSITORY="CaskPort/wine",RUNNER_TEMP=str(root)),patch.object(t,"run_pe",side_effect=run),patch.object(t,"native_lane",side_effect=lambda mode,root,work,trace:run(0,mode,root,work,trace)):
                    with contextlib.redirect_stdout(io.StringIO()):rc=t.main()
                self.assertEqual(rc,int(failure!="none"))
                if failure=="none":self.assertEqual(calls,[(0,m) for m in t.NATIVE]+list(t.PE))
                elif failure=="unknown":self.assertEqual(calls,[(0,"reference")])
                else:self.assertEqual(calls,[(0,m) for m in t.NATIVE])

if __name__=="__main__":unittest.main()
