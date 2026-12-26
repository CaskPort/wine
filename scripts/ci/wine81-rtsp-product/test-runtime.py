#!/usr/bin/env python3
"""Synthetic gate negatives plus real local child lifecycle; no RTSP claim."""
import os
from pathlib import Path
import tempfile
import unittest
import sys
import json
import gate
import runtime

HEADER="a"*64
START="\n".join((
    "RTSP_RUNTIME_ISOLATION mode=startup loopback-only=yes non-root=yes credential-empty=yes",
    "RTSP_FIXTURE mode=finite live=0 startup_waiting=1 advancing_frames=4",
    "RTSP_FIXTURE mode=live live=1 startup_waiting=0 advancing_frames=4",
    "RTSP_HOST_PASS: verified finite control and active live decoded frames"))+"\n"
STALL="\n".join((
    "RTSP_STALL_HEADER_SHA256 "+HEADER,
    "RTSP_STALL_ISOLATION mode=leaky loopback-only=yes non-root=yes credential-empty=yes",
    "RTSP_STALL_CASE mode=leaky result=UNVERIFIED:no-proven-rtp-hold hold_ms=5501 rtp_min=1 rtp_max=2 rtp_end=3 guest_frames=0",
    "RTSP_STALL_ISOLATION mode=no-resume loopback-only=yes non-root=yes credential-empty=yes",
    "RTSP_STALL_CASE mode=no-resume result=UNVERIFIED:no-proven-rtp-resume hold_ms=5502 rtp_min=4 rtp_max=4 rtp_end=4 guest_frames=0",
    "RTSP_STALL_ISOLATION mode=none loopback-only=yes non-root=yes credential-empty=yes",
    "RTSP_STALL_CASE mode=none result=STALL_AND_RECOVERY_OBSERVED hold_ms=5503 rtp_min=5 rtp_max=5 rtp_end=6 guest_frames=4",
    "RTSP_STALL_PASS same-flow=yes decoded-after-rtp=yes"))+"\n"


class Gate(unittest.TestCase):
    def test_projection_policy_only(self):
        self.assertEqual(gate.validate_projection(START,STALL,HEADER)["none"]["guest_frames"],4)
        for a,b,h in ((START.replace("startup_waiting=1","startup_waiting=0"),STALL,HEADER),
                      (START.replace("mode=live live=1","mode=live live=0"),STALL,HEADER),
                      (START.replace("advancing_frames=4","advancing_frames=3"),STALL,HEADER),
                      (START+START,STALL,HEADER),(START,STALL,"b"*64),
                      (START,STALL.replace("hold_ms=5503","hold_ms=5499"),HEADER),
                      (START,STALL.replace("rtp_min=5 rtp_max=5 rtp_end=6","rtp_min=5 rtp_max=6 rtp_end=7"),HEADER),
                      (START,STALL.replace("rtp_min=5 rtp_max=5 rtp_end=6","rtp_min=5 rtp_max=5 rtp_end=5"),HEADER),
                      (START,STALL.replace("guest_frames=4","guest_frames=3"),HEADER),
                      (START,STALL.replace("rtp_min=1 rtp_max=2","rtp_min=2 rtp_max=2"),HEADER),
                      (START,STALL.replace("rtp_min=4 rtp_max=4 rtp_end=4","rtp_min=4 rtp_max=4 rtp_end=5"),HEADER),
                      (START,STALL.replace("credential-empty=yes","credential-empty=no"),HEADER),
                      (START,STALL.replace("RTSP_STALL_PASS same-flow=yes decoded-after-rtp=yes","RTSP_STALL_UNVERIFIED"),HEADER)):
            with self.assertRaises(ValueError):
                gate.validate_projection(a,b,h)

    def test_cleanup_required(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            (p/"startup.log").write_text(START);(p/"stall.log").write_text(STALL)
            good=dict(rc=0,timeout=False,group_clean=True,root_scan_clean=True)
            clean={"owned_root_scan_clean":True,"private_root_removed":True}
            (p/"cleanup.json").write_text(json.dumps(clean))
            (p/"lane-status.json").write_text(json.dumps({"startup":good,"stall":good}))
            gate.verify(p,HEADER)
            for key,value in (("rc",1),("timeout",True),("group_clean",False),("root_scan_clean",False)):
                (p/"lane-status.json").write_text(json.dumps({"startup":good,"stall":good|{key:value}}))
                with self.assertRaises(ValueError):gate.verify(p,HEADER)
            (p/"lane-status.json").write_text(json.dumps({"startup":good,"stall":good}))
            for key in clean:
                (p/"cleanup.json").write_text(json.dumps(clean|{key:False}))
                with self.assertRaises(ValueError):gate.verify(p,HEADER)

    def test_real_subprocess_normal_failure_timeout_and_retained_group(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            def run(name,code,seconds=2):
                return runtime.run_group([sys.executable,"-c",code],os.environ,p/name,seconds)
            good=run("good","print('real child')")
            self.assertEqual(good,dict(rc=0,timeout=False,group_clean=True))
            bad=run("bad","raise SystemExit(3)")
            self.assertEqual(bad["rc"],3)
            slow=run("slow","import time;time.sleep(10)",.2)
            self.assertTrue(slow["timeout"])
            orphan=run("orphan","import subprocess;subprocess.Popen(['sleep','30'])")
            self.assertEqual(orphan["rc"],0)
            self.assertFalse(orphan["group_clean"])

if __name__=="__main__":unittest.main(verbosity=2)
