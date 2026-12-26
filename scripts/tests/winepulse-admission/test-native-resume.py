"""Exact sequence classification, inventory, and cleanup behavior."""
import contextlib
import io
import hashlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_resume as n
from runtime_gate import signal

class Controls(unittest.TestCase):
    def test_actual_previous_payload_and_loss_hash(self):
        x=signal(144000,11)
        self.assertEqual(hashlib.sha256(x).hexdigest(),"3b7f1224f2f4077f43293ae63fb332cb710437eea9bcdffe80223c1863e4a453")
        self.assertEqual(hashlib.sha256(x[720*4:]).hexdigest(),"bb86d13f1cc3bcaec6f42e7092cd40ecc6947d2000145957c0dfd78dfb1102b4")
        self.assertEqual(hashlib.sha256(x[:-240*4]).hexdigest(),"e8928f5832d87f09112906c0b23ea2dfee546c234987aef4e914e1087af1ada3")
    def test_alignment_exact_and_single_loss(self):
        expected=signal(1000,11);z=bytes(400)
        trace=[];n.alignment(z+expected+z,expected,trace)
        self.assertIn("single_missing_segment=exact",trace[-1])
        for label,data,first,last in (
            ("leading",expected[40:],0,9),
            ("tail",expected[:-40],990,999),
            ("contiguous_internal",expected[:400]+expected[440:],100,109)):
            trace=[]
            with self.assertRaises(ValueError):n.alignment(z+data+z,expected,trace)
            self.assertIn("single_missing_segment="+label,trace[-1])
            self.assertIn(f"first_missing_index={first} last_missing_index={last}",trace[-1])
    def test_wrong_content_extra_and_silence_red(self):
        expected=signal(1000,11)
        for bad in (expected[:400]+bytes(400)+expected[400:],expected+expected[:4],
                    expected[:400]+expected[404:]+expected[400:404],expected[40:-40]):
            trace=[]
            with self.assertRaises(ValueError):n.alignment(bad,expected,trace)
            self.assertEqual(len(trace),3)
    def test_inventory_and_clean_red_continuation(self):
        self.assertEqual(n.TRIALS,("reference","force","force-hold","force-prewarm"))
        self.run_main(False)
    def test_unknown_cleanup_stops(self):
        self.run_main(True)
    def run_main(self,unknown):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();(root/"results").mkdir();calls=[]
            def run(mode,root,work,trace):
                calls.append(mode);(work/"capture.pcm").write_bytes(b"private")
                if not unknown:(work/"unknown-lane-state").unlink()
                if len(calls)==1:raise ValueError("example failure")
            with patch.dict(os.environ,RUNNER_ENVIRONMENT="github-hosted",GITHUB_REPOSITORY="CaskPort/wine",
                    RUNNER_TEMP=str(root)),patch.object(n,"run_lane",side_effect=run):
                with contextlib.redirect_stdout(io.StringIO()):self.assertEqual(n.main(),1)
            self.assertEqual(calls,list(n.TRIALS[:1] if unknown else n.TRIALS))
            self.assertEqual(len(list((root/"results").iterdir())),len(calls))
            self.assertEqual(len(list(root.glob("audio-fixture.*"))),int(unknown))

if __name__=="__main__":unittest.main()
