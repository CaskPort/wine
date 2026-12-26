"""Private PA object/route association, independent partial receipts and guards."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import capture
from terminal_capture import TRIALS
from terminal_trace import pa_summary,wine_summary,terminal_summary,UNKNOWN_INDEX

PID,INDEX=12,9
def row(event,arg=0,t=1000,read=800,write=1000,age=100,valid=1,pid=PID,index=INDEX,
        result=0,obj="abc",state=2):
    return f"{pid} {obj} {index} {state} {t} {event} {arg} {result} {valid} 1 {read} {write} 5000 10 {age}\n"

def fixture(native=False,age=100,valid=1,read=800,write=1000):
    return (row("cork",0,100)+row("write",1920,200)+row("write",1920,300,pid=99)+
            row("timing",0,900,age=age,valid=valid,read=read,write=write)+
            row("drain" if native else "cork",0 if native else 1,1000)+row("disconnect",0,1100))

class Controls(unittest.TestCase):
    def test_exact_route_and_stale_unknown(self):
        for native in (False,True):
            good,ok=pa_summary(fixture(native),PID,INDEX,0 if native else 32)
            self.assertTrue(ok);self.assertIn("successful_nonzero_writes=1",good[0])
            self.assertTrue(any(("pa_event=drain" if native else "pa_event=cork") in x for x in good))
            self.assertTrue(any("cached_pending_bytes=200" in x for x in good))
            for bad in (fixture(native,age=5001),fixture(native,age=-1),fixture(native,valid=0),
                        fixture(native,read=-1),fixture(native,read=1100,write=1000)):
                result,_=pa_summary(bad,PID,INDEX,0 if native else 32)
                self.assertFalse(any("cached_pending_bytes=200" in x for x in result))
            # A getter from before the last write cannot be its terminal queue evidence.
            old=fixture(native).replace(row("timing",0,900),row("timing",0,150))
            result,_=pa_summary(old,PID,INDEX,0 if native else 32)
            self.assertFalse(any("cached_pending_bytes=200" in x for x in result))
    def test_partial_and_associated_terminal_retained(self):
        s=fixture()
        for data in (s.replace(row("disconnect",0,1100),""),
                     s.replace(row("disconnect",0,1100),row("disconnect",0,1100,index=UNKNOWN_INDEX,state=4)),
                     s.replace("cork 1","cork 0"),
                     s.replace("write 1920 0","write 1920 -1",1)):
            result,ok=pa_summary(data,PID,INDEX,32)
            self.assertFalse(ok);self.assertIn("pa_route_stream_match=true",result[0])
        partial=s.replace(row("disconnect",0,1100),row("unref",0,1100,index=UNKNOWN_INDEX,state=4))
        result,ok=pa_summary(partial,PID,INDEX,32)
        self.assertFalse(ok);self.assertTrue(any("identity=associated_unknown_index" in x for x in result))
        self.assertTrue(any("not_final_reference_proof=true" in x for x in result))
    def test_reject_bad_route_conflict_malformed(self):
        s=fixture()
        for data,pid,index in ((s,99,8),(s,PID,10),(s+"OVERFLOW 12\n",PID,INDEX),
                               (s.rstrip("\n"),PID,INDEX),
                               (s+row("unref",0,1200,index=8),PID,INDEX),
                               (s+row("unref",0,1200,obj="def"),PID,INDEX)):
            with self.assertRaises(ValueError): pa_summary(data,pid,index,32)
    def test_health_and_independent_debug(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"terminal.pa";p.write_text(fixture(True))
            marker=p.with_name(p.name+".healthy")
            out,ok=terminal_summary(p,None,PID,INDEX,0,144000)
            self.assertFalse(ok);self.assertIn("health unproven",out[0])
            marker.write_bytes(b"healthy\n")
            out,ok=terminal_summary(p,None,PID,INDEX,0,144000)
            self.assertTrue(ok);self.assertIn("pa_route_stream_match=true",out[0])
            marker.write_bytes(b"")
            out,ok=terminal_summary(p,None,PID,INDEX,0,144000)
            self.assertFalse(ok)
            marker.unlink();foreign=Path(d)/"other";foreign.write_bytes(b"healthy\n");marker.symlink_to(foreign)
            out,ok=terminal_summary(p,None,PID,INDEX,0,144000)
            self.assertFalse(ok)
            debug=Path(d)/"wine";debug.write_text("1:trace:pulse:pulse_get_position 0x123 Position: 576000\n"
                     "2:trace:winmm:WOD_Close (0x23)\n3:trace:mmdevapi:client_Stop (0x44)\n")
            out,ok=terminal_summary(p,debug,PID,INDEX,32,144000)
            self.assertFalse(ok);self.assertTrue(any("wine_clock_last_before_stop=576000" in x for x in out))
    def test_wine_partial_debug(self):
        lines=("1:trace:pulse:pulse_get_position 0x123 Position: 570240\n"
               "2:trace:pulse:pulse_get_position 0x123 Position: 576000\n"
               "3:trace:winmm:WOD_Close (0x23)\n4:trace:mmdevapi:client_Stop (0x44)\n")
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"wine";p.write_text(lines)
            out,ok=wine_summary(p,144000);self.assertTrue(ok)
            self.assertIn("wine_clock_last_before_stop=576000",out[0]);self.assertIn("wave_close,stop",out[1])
            for bad in (lines.replace("client_Stop","client_Start"),
                        lines.replace("0x123 Position: 570240","0x888 Position: 570240"),
                        lines.replace("WOD_Close","WOD_Open")):
                p.write_text(bad)
                out,ok=wine_summary(p,144000);self.assertFalse(ok);self.assertTrue(out)
    def test_inventory_and_unknown_cleanup(self):
        self.assertEqual(TRIALS,((0,"variable-close","trivial"),(32,"close","trivial"),
            (32,"hold","trivial"),(64,"close","trivial"),(64,"hold","trivial")))
        for unknown in (False,True):
            with tempfile.TemporaryDirectory() as d:
                root=Path(d).resolve();(root/"results").mkdir();calls=[]
                def run(bits,mode,method,root,work,trace,rewind=None,terminal=False):
                    self.assertEqual(rewind,"disabled");self.assertTrue(terminal);calls.append((bits,mode,method))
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
