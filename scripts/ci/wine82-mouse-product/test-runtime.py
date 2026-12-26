#!/usr/bin/env python3
"""Real local child lifecycle controls; historical receipt mutations are optional."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import zipfile

import gate
import runtime


def process_controls():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        def launch(name,code,seconds=2):
            return runtime.run_group([sys.executable,"-c",code],os.environ,root/name,seconds)
        good=launch("good","print('actual child')")
        assert good=={"rc":0,"timeout":False,"process_group_clean":True}
        assert launch("bad","raise SystemExit(4)")["rc"]==4
        assert launch("timeout","import time;time.sleep(10)",.2)["timeout"] is True
        row=launch("orphan","import subprocess;subprocess.Popen(['sleep','30'])")
        assert row["rc"]==0 and row["process_group_clean"] is False
    print("MOUSE82_RUNTIME_CONTROL_PASS 4 real child lifecycle cases")


def historical(path,abi,oracle):
    with tempfile.TemporaryDirectory() as td:
        root=Path(td)
        with zipfile.ZipFile(path) as z:
            # Inputs are already independently authenticated historical CI evidence.
            for m in z.infolist():
                assert not m.is_dir() and not m.filename.startswith("/") and ".." not in Path(m.filename).parts
                assert m.file_size<2*1024*1024
            z.extractall(root)
        tested=(root/"matrix/tested.sha256").read_text().splitlines()
        hashes={"wine":tested[0].split()[0],"wineserver":tested[1].split()[0]}
        mod=gate.oracle_module(oracle)
        gate.validate_lanes(root,abi,mod,hashes)
        def mutate(name,edit):
            p=root/name; raw=p.read_bytes()
            try:
                x=json.loads(raw);edit(x);p.write_text(json.dumps(x))
                try:gate.validate_lanes(root,abi,mod,hashes)
                except (ValueError,KeyError):pass
                else:raise AssertionError("mutation accepted "+name)
            finally:p.write_bytes(raw)
        mutate("matrix/result.json",lambda x:x.pop("resize"))
        mutate("matrix/result.json",lambda x:x.update(caption="FAIL"))
        mutate("matrix/coordinate.json",lambda x:x["samples"][1].update(raw_count=0))
        mutate("matrix/leave-raw.json",lambda x:x.update(legacy_move_count=1))
        mutate("tracking/tracking.json",lambda x:x["capture-observe"].update(status="PASS"))
        mutate("tracking/tracking.json",lambda x:x["cross-thread-child"].update(status="FAIL"))
        mutate("tracking/identity.json",lambda x:x["tid"].update({"2":x["tid"]["0"]}))
        mutate("startup/results.json",lambda x:x[f"observer{abi}"].update(drained=False))
        mutate("startup/results.json",lambda x:x[f"pe{abi}-fault"].update(rc=1))
        # Wrong installed binary digests cannot be accepted.
        try:gate.validate_lanes(root,abi,mod,hashes|{"wine":"0"*64})
        except ValueError:pass
        else:raise AssertionError("wrong installed digest")
        print(f"MOUSE82_HISTORICAL_POLICY_PASS PE{abi}: authentic prior result and 10 negatives")


if __name__=="__main__":
    a=argparse.ArgumentParser()
    a.add_argument("--historical",type=Path)
    a.add_argument("--abi",type=int,choices=(32,64))
    a.add_argument("--oracle",type=Path)
    v=a.parse_args()
    process_controls()
    if v.historical:historical(v.historical,v.abi,v.oracle)
