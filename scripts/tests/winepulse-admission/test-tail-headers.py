"""Exact payload identity, strict original oracle and honest prerequisites."""
import contextlib,io,os,tempfile,unittest,hashlib
from pathlib import Path
from unittest.mock import patch
import tail_headers as t

class Controls(unittest.TestCase):
    def test_same_payload_differing_headers(self):
        self.assertEqual(t.layout("single"),(1,144000,0,144000))
        self.assertEqual(t.layout("single-tail"),(1,153600,0,153600))
        self.assertEqual(t.layout("two-tail"),(2,144000,9600,153600))
        a,g,s=t.payload("single");a1,g1,p1=t.payload("single-tail");a2,g2,p2=t.payload("two-tail")
        self.assertEqual((a,g),(a1,g1));self.assertEqual((a,g),(a2,g2))
        self.assertTrue(not any(g));self.assertEqual(s,a);self.assertEqual(p1,p2);self.assertEqual(p1,a+g)
        self.assertEqual(hashlib.sha256(a).hexdigest(),"8e7bdb4a6187e443f5967b8d3101081ee555d9c23b79c14bf2285b06de63ed6a")
    def test_original_oracle_plus_literal(self):
        a,g,_=t.payload("two-tail");z=bytes(9600*4)
        for data in (z+a+z,z+a+g+z):t.exact_pcm(data,[])
        for data in (z+a[:-240*4]+g+z,z+a[240*4:]+g+z,z+a+g+a[:4]+z,z+a[:100]+b"\x01"+a[101:]+g+z):
            with self.assertRaises(ValueError):t.exact_pcm(data,[])
    def test_native_prereq_and_unknown_cleanup(self):
        self.assertEqual(t.NATIVE,("single","single-tail"))
        self.assertEqual(len(t.PE),6)
        for failure in ("none","single","single-tail","unknown"):
            with tempfile.TemporaryDirectory() as d:
                root=Path(d).resolve();(root/"results").mkdir();calls=[]
                def run(bits,mode,root,work,trace):
                    calls.append((bits,mode))
                    if failure!="unknown":(work/"unknown-lane-state").unlink()
                    if not bits and failure in (mode,"unknown"):raise ValueError("test failure")
                with patch.dict(os.environ,RUNNER_ENVIRONMENT="github-hosted",GITHUB_REPOSITORY="CaskPort/wine",RUNNER_TEMP=str(root)),patch.object(t,"run_lane",side_effect=run):
                    with contextlib.redirect_stdout(io.StringIO()):rc=t.main()
                self.assertEqual(rc,int(failure!="none"))
                if failure=="none":self.assertEqual(calls,[(0,m) for m in t.NATIVE]+list(t.PE))
                elif failure=="single":self.assertEqual(calls,[(0,m) for m in t.NATIVE]+[(b,m) for b,m in t.PE if m!="single"])
                elif failure=="single-tail":self.assertEqual(calls,[(0,m) for m in t.NATIVE]+[(b,m) for b,m in t.PE if m=="single"])
                else:self.assertEqual(calls,[(0,"single")])
if __name__=="__main__":unittest.main()
