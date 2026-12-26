"""Native null-sink mode, exact 5-lane inventory and cleanup continuation controls."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import rewind_capture as r

class Controls(unittest.TestCase):
    def test_inventory_and_exact_module_arguments(self):
        self.assertEqual(r.TRIALS,(("pacat","close","default"),("pacat","close","disabled"),
                                  ("fixed","close","default"),("fixed","close","disabled"),
                                  ("fixed","prime","disabled")))
        default="sink_name=gate format=s16le rate=48000 channels=2"
        self.assertEqual(r.module_args("default"),default)
        self.assertEqual(r.module_args("disabled"),default+" norewinds=true")
        for mode in ("default","disabled"):
            item={"name":"module-null-sink","argument":r.module_args(mode)}
            line=r.module_witness([{"name":"module-native-protocol-unix"},item],mode)
            self.assertEqual(line,"sink_module=module-null-sink argument="+r.module_args(mode).replace(" ",";"))
            for bad in ([],[item,item],[dict(item,argument=default+" norewinds=false")],
                        [dict(item,argument="")],[{"name":"unexpected","argument":r.module_args(mode)}]):
                with self.assertRaises(ValueError): r.module_witness(bad,mode)
        with self.assertRaises(ValueError): r.module_args("invalid")

    def test_cleanup_unknown_stops_and_retains(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();(root/"results").mkdir()
            summary=root/"summary.log"
            def unknown(client,edge,mode,root,work,trace):
                (work/"capture.pcm").write_bytes(b"private")
                raise ValueError("cleanup unknown")
            with patch.dict(os.environ,RUNNER_ENVIRONMENT="github-hosted",
                            GITHUB_REPOSITORY="CaskPort/wine",RUNNER_TEMP=str(root),
                            GITHUB_STEP_SUMMARY=str(summary)),patch.object(r,"capture_native",side_effect=unknown) as lane:
                with contextlib.redirect_stdout(io.StringIO()): self.assertEqual(r.main(),1)
                self.assertEqual(lane.call_count,1)
                self.assertEqual(len(list((root/"results").iterdir())),1)
                retained=list(root.glob("audio-fixture.*"))
                self.assertEqual(len(retained),1)
                self.assertTrue((retained[0]/"capture.pcm").is_file())
                self.assertIn("private_work_retained",(root/"results"/"pacat-close-default-rewind.log").read_text())

    def test_clean_red_continues_all_five(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();(root/"results").mkdir()
            summary=root/"summary.log"
            count=0
            def run(client,edge,mode,root,work,trace):
                nonlocal count
                count+=1
                (work/"unknown-lane-state").unlink()
                if count==1: raise ValueError("strict PCM rejection")
            with patch.dict(os.environ,RUNNER_ENVIRONMENT="github-hosted",
                            GITHUB_REPOSITORY="CaskPort/wine",RUNNER_TEMP=str(root),
                            GITHUB_STEP_SUMMARY=str(summary)),patch.object(r,"capture_native",side_effect=run):
                with contextlib.redirect_stdout(io.StringIO()): self.assertEqual(r.main(),1)
                self.assertEqual(count,5)
                self.assertEqual(len(list((root/"results").iterdir())),5)
                self.assertFalse(list(root.glob("audio-fixture.*")))
                self.assertIn("NOT_VERIFIED",(root/"results"/"pacat-close-default-rewind.log").read_text())

if __name__=="__main__": unittest.main()
