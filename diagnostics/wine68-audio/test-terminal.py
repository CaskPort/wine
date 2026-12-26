"""Terminal trace independent parsing controls, actual inventory, cleanup."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import capture
from terminal_capture import TRIALS
from terminal_trace import pa_summary,wine_summary,terminal_summary

PID,INDEX=12,9
def row(event,arg=0,t=1000,read=800,write=1000,age=100,valid=1,pid=PID,index=INDEX,result=0):
    return f"{pid} {index} {t} {event} {arg} {result} {valid} 1 {read} {write} 5000 10 {age}\n"

def fixture(native=False,age=100,valid=1,read=800,write=1000):
    return (row("cork",0,100)+row("write",1920,200)+
            row("write",1920,300,pid=99,index=9)+
            row("drain" if native else "cork",0 if native else 1,1000,
                age=age,valid=valid,read=read,write=write)+row("disconnect",0,1100))

class Controls(unittest.TestCase):
    def test_exact_route_positive_and_stale_unknown(self):
        for native in (False,True):
            good=pa_summary(fixture(native),PID,INDEX,0 if native else 32)
            self.assertIn("successful_nonzero_writes=1",good[0])
            self.assertIn("cached_pending_bytes=200",good[2])
            for bad in (fixture(native,age=5001),fixture(native,age=-1),
                        fixture(native,valid=0),fixture(native,read=-1),
                        fixture(native,read=1100,write=1000)):
                self.assertIn("cached_pending_bytes=unknown",pa_summary(bad,PID,INDEX,0 if native else 32)[2])
    def test_reject_bad_route_or_malformed_calls(self):
        s=fixture()
        for data,pid,index in ((s,99,8),(s,PID,10),(s+"OVERFLOW 12\n",PID,INDEX),(s.rstrip("\n"),PID,INDEX),
                               (s.replace("disconnect 0","disconnect 1"),PID,INDEX),
                               (s.replace("write 1920 0","write 1920 -1",1),PID,INDEX),
                               (s.replace("cork 1","cork 0"),PID,INDEX),
                               (s.replace(row("disconnect",0,1100),""),PID,INDEX)):
            with self.assertRaises(ValueError): pa_summary(data,pid,index,32)
    def test_missing_or_invalid_health_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"terminal.pa";p.write_text(fixture(True))
            marker=p.with_name(p.name+".healthy")
            with self.assertRaises(ValueError): terminal_summary(p,None,PID,INDEX,0,144000)
            marker.write_bytes(b"healthy\n")
            self.assertIn("pa_route_stream_match=true",terminal_summary(p,None,PID,INDEX,0,144000)[0])
            marker.write_bytes(b"")
            with self.assertRaises(ValueError): terminal_summary(p,None,PID,INDEX,0,144000)
            marker.unlink()
            foreign=Path(d)/"other";foreign.write_bytes(b"healthy\n")
            marker.symlink_to(foreign)
            with self.assertRaises(ValueError): terminal_summary(p,None,PID,INDEX,0,144000)

    def test_wine_clock_and_terminal_order(self):
        lines=("123:trace:pulse:pulse_get_position 0x123 Position: 570240\n"
               "124:trace:pulse:pulse_get_position 0x123 Position: 576000\n"
               "124:trace:winmm:WOD_Close (0x23)\n"
               "124:trace:mmdevapi:client_Stop (0x44)\n")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"wine"
            p.write_text(lines)
            out=wine_summary(p,144000)
            self.assertIn("wine_clock_last_before_stop=576000",out[0])
            self.assertIn("wave_close,stop",out[1])
            for bad in (lines.replace("client_Stop","client_Start"),
                        lines.replace("0x123 Position: 570240","0x888 Position: 570240"),
                        lines.replace("WOD_Close","WOD_Open")):
                p.write_text(bad)
                with self.assertRaises(ValueError): wine_summary(p,144000)
    def test_inventory_and_unknown_cleanup(self):
        self.assertEqual(TRIALS,((0,"variable-close","trivial"),(32,"close","trivial"),
            (32,"hold","trivial"),(64,"close","trivial"),(64,"hold","trivial")))
        for unknown in (False,True):
            with tempfile.TemporaryDirectory() as d:
                root=Path(d).resolve();(root/"results").mkdir()
                calls=[]
                def run(bits,mode,method,root,work,trace,rewind=None,terminal=False):
                    self.assertEqual(rewind,"disabled");self.assertTrue(terminal)
                    calls.append((bits,mode,method))
                    (work/"terminal.pa").write_text("private")
                    if not unknown: (work/"unknown-lane-state").unlink()
                    if len(calls)==1: raise ValueError("example failure")
                with patch.dict(os.environ,RUNNER_ENVIRONMENT="github-hosted",GITHUB_REPOSITORY="CaskPort/wine",
                        RUNNER_TEMP=str(root),GITHUB_STEP_SUMMARY=str(root/"summary.log")),patch.object(capture,"capture",side_effect=run):
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.assertEqual(capture.main(TRIALS,rewind="disabled",terminal=True),1)
                self.assertEqual(calls,list(TRIALS[:1] if unknown else TRIALS))
                self.assertEqual(len(list((root/"results").iterdir())),len(calls))
                retained=list(root.glob("audio-fixture.*"))
                self.assertEqual(len(retained),int(unknown))
                if unknown: self.assertTrue((retained[0]/"terminal.pa").is_file())

if __name__=="__main__": unittest.main()
