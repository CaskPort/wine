"""No-rewind archive diagnostic route/format, exact inventory and cleanup."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import capture
from wine_rewind_capture import TRIALS


class Controls(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(len(TRIALS),17)
        self.assertEqual(len(set(TRIALS)),17)
        self.assertEqual(TRIALS[0],(0,"fixed-close","trivial"))
        for method in ("trivial","auto"):
            self.assertEqual({mode for b,mode,m in TRIALS if b==0 and m==method},
                {"variable-close","variable-prime"} | ({"fixed-close"} if method=="trivial" else set()))
            for bits in (32,64):
                self.assertEqual({mode for b,mode,m in TRIALS if b==bits and m==method},{"close","hold","prime"})

    def test_route_metadata(self):
        def check(label,bits,rate_mode,method,observed,match="true"):
            capture.require_comparison_metadata({"resample":observed,"same_rate_s16_stereo":match},
                label,bits,rate_mode,method)
        for method in ("trivial","auto"):
            named="trivial" if method=="trivial" else "speex-float-1"
            for bits,rate_mode in ((0,"variable"),(32,None),(64,None)):
                check("playback",bits,rate_mode,method,named)
                for bad in ("unreported","copy","speex-float-2","speex-float-1" if method=="trivial" else "trivial"):
                    with self.assertRaises(ValueError): check("playback",bits,rate_mode,method,bad)
                with self.assertRaises(ValueError): check("playback",bits,rate_mode,method,named,"false")
                for parsed in ("unreported","copy"): check("recorder",bits,rate_mode,method,parsed)
                with self.assertRaises(ValueError): check("recorder",bits,rate_mode,method,named)
            for parsed in ("unreported","copy"):
                check("playback",0,"fixed",method,parsed)
            with self.assertRaises(ValueError): check("playback",0,"fixed",method,named)
        for label in ("sink","monitor"):
            check(label,0,"fixed","trivial",None)
            with self.assertRaises(ValueError): check(label,0,"fixed","trivial",None,"false")

    def test_clean_red_still_executes_all_no_rewind_rows(self):
        self.check_main(False)

    def test_unknown_cleanup_stops_and_retains(self):
        self.check_main(True)

    def check_main(self,unknown):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve(); (root/"results").mkdir()
            calls=[]
            def run(bits,mode,method,root,work,trace,rewind=None):
                self.assertEqual(rewind,"disabled")
                calls.append((bits,mode,method))
                (work/"capture.pcm").write_bytes(b"private")
                if not unknown: (work/"unknown-lane-state").unlink()
                if len(calls)==1: raise ValueError("strict rejection" if not unknown else "cleanup unknown")
            with patch.dict(os.environ,RUNNER_ENVIRONMENT="github-hosted",GITHUB_REPOSITORY="CaskPort/wine",
                    RUNNER_TEMP=str(root),GITHUB_STEP_SUMMARY=str(root/"summary.log")),patch.object(capture,"capture",side_effect=run):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(capture.main(TRIALS,rewind="disabled"),1)
            self.assertEqual(calls,list(TRIALS[:1] if unknown else TRIALS))
            self.assertEqual(len(list((root/"results").iterdir())),len(calls))
            log=(root/"results"/"pe0-fixed-close-trivial-audio.log").read_text()
            self.assertIn("configured_rewind=disabled",log)
            self.assertIn("NOT_VERIFIED",log)
            retained=list(root.glob("audio-fixture.*"))
            self.assertEqual(len(retained),int(unknown))
            if unknown:
                self.assertTrue((retained[0]/"capture.pcm").is_file())
                self.assertIn("private_work_retained",log)


if __name__=="__main__": unittest.main()
