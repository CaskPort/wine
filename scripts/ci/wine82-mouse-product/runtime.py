#!/usr/bin/env python3
"""Run the exact prior Sway fixture against the sealed #82 product."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

import gate
import seal

HERE=Path(__file__).resolve().parent
OBS="a9ca593c2ab1b06c08e94f7469372948b9f39dce"
BLOBS={
"control.c":"dcace4914755b9f8bf2083f12d8039e9f28af97a",
"observer.cpp":"803ddbf72d75f2c7612c8003680cb3eceaae2cbc",
"raw-observer.cpp":"7905c3cf5c31db61f2f1c4d0ea8fed6c7778d355",
"tracking-observer.cpp":"4571043946a957b17c16f5b026b34592603e4dad",
"oracle.py":"6288185901113e2ccd4bb8f728b742980111bd4f",
"run.py":"afdac39dec612dbd1a57644c437c0ff0e362c7b5",
"matrix.py":"896ecb0c44d764882dca3f3d3f4d309b6aeda61c",
"focused-matrix.py":"e9290c025908e61f1213e8e1143d60336937ccdf",
"tracking-native.py":"1d4fd61c10dd31c2f4a511346b75c9871de17c62",
"seat.py":"93f00a0b7de30be1fa0758436fd8645b7521d05a",
"lane.sh":"9f910fe652dbcf98d5d2a69a7604b1aabb73fd7a",
"focused-lane.sh":"e9a7fc02cc3a816f637274741d11d32cb61ea65a",
"tracking-lane.sh":"acab4429f602d38000fe9fbc40e508383a9683ec",
"test-oracle.py":"7e385b63ace7754430a2852be247955858a432f1",
"test_matrix.py":"dcdc647626587db332a916c59df292353b3a37ed",
}
req=gate.req
CAP=2*1024*1024


def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True,timeout=20).strip()


def fixture(root):
    req(git(root,"rev-parse","HEAD")==OBS and not git(root,"status","--porcelain","--untracked-files=all"),
        "exact clean fixture checkout")
    d=root/"diagnostics/wine68-wayland-unlock"
    for n,blob in BLOBS.items():
        p=d/n
        req(p.is_file() and not p.is_symlink() and git(root,"hash-object",str(p))==blob,
            "exact original fixture blob "+n)
    return d


def group_exists(pid):
    try:os.killpg(pid,0);return True
    except ProcessLookupError:return False
    except PermissionError:return True


def terminate_group(p):
    if group_exists(p.pid):
        try:os.killpg(p.pid,signal.SIGTERM)
        except (ProcessLookupError,PermissionError):pass
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:pass
        if group_exists(p.pid):
            try:os.killpg(p.pid,signal.SIGKILL)
            except (ProcessLookupError,PermissionError):pass
    try:p.wait(timeout=5)
    except subprocess.TimeoutExpired:pass


def run_group(args,env,log,limit):
    timeout=False
    with log.open("xb") as f:
        p=subprocess.Popen(args,env=env,stdout=f,stderr=subprocess.STDOUT,
                           stdin=subprocess.DEVNULL,start_new_session=True)
        try:
            deadline=time.monotonic()+limit
            while p.poll() is None:
                if time.monotonic()>deadline or log.stat().st_size>CAP:
                    timeout=True;terminate_group(p);break
                time.sleep(.1)
            rc=p.poll()
            deadline=time.monotonic()+3
            while group_exists(p.pid) and time.monotonic()<deadline:time.sleep(.1)
            clean=not group_exists(p.pid)
            if not clean:terminate_group(p)
            if log.stat().st_size>CAP:timeout=True
        except BaseException:
            terminate_group(p);raise
    return dict(rc=rc,timeout=timeout,process_group_clean=clean)


def lane(src,install,logs,abi,kind):
    script,mode,limit={
        "startup":("lane.sh","startup",780),
        "matrix":("focused-lane.sh","focusedmatrix",420),
        "tracking":("tracking-lane.sh","tracking",420),
    }[kind]
    # Short private root preserves Wayland UNIX socket path limits. The
    # original fixture's mktemp/cleanup runs inside this root unchanged.
    scratch=Path(tempfile.mkdtemp(prefix="w82-",dir="/tmp"))
    env=dict(PATH="/usr/bin:/bin",HOME=os.environ["RUNNER_TEMP"],LC_ALL="C",
             GITHUB_ACTIONS="true",RUNNER_ENVIRONMENT="github-hosted",TMPDIR=str(scratch))
    result=run_group(["bash",str(src/script),str(install),str(logs),str(abi),mode],
                     env,logs/"outer-step.log",limit)
    if not any(scratch.iterdir()) and result["process_group_clean"]:
        scratch.rmdir()
    result["private_temp_removed"]=not scratch.exists()
    if kind!="startup":
        (logs/"status.txt").write_text(f"EXIT {result['rc']}\n")
    return result


def main():
    if len(sys.argv)==3 and sys.argv[1]=="--check-fixture":
        src=fixture(Path(sys.argv[2]).resolve())
        for name,extra in (("test-oracle.py",[]),("test_matrix.py",[]),
                          ("focused-matrix.py",["--self-test"]),("tracking-native.py",["--self-test"])):
            subprocess.run([sys.executable,"-B",str(src/name),*extra],check=True,timeout=30)
        return
    req(len(sys.argv)==6,"usage runtime.py PINS INSTALL FIXTURE EVIDENCE ABI")
    pins,install,obs,root=map(lambda x:Path(x).resolve(),sys.argv[1:5])
    abi=int(sys.argv[5]);req(abi in (32,64),"ABI")
    p=seal.validate_pins(json.loads(pins.read_text()))
    seal.consumer_context(os.environ,p)
    req(not any(k in os.environ for k in ("GH_TOKEN","GITHUB_TOKEN","ACTIONS_ID_TOKEN_REQUEST_TOKEN")),
        "runtime credentials")
    record=json.loads((root/"archive-seal.json").read_text())
    req(record["merge"]==p["merge"] and record["run"]==p["run_id"] and record["inner"]==p["inner_sha256"]
        and record["boot_abi"]==[32,64],"authentic same archive and boot receipt")
    src=fixture(obs)
    hashes={}
    for name,path in (("wine","bin/wine"),("wineserver","bin/wineserver"),
                      ("winewayland","lib/wine/x86_64-unix/winewayland.so")):
        f=install/path
        req(f.is_file() and f.resolve().is_relative_to(install),"installed payload "+name)
        hashes[name]=seal.sha(f)
    (root/"install-hashes.json").write_text(json.dumps(hashes,indent=2)+"\n")
    rows={}
    for mode in ("startup","matrix","tracking"):
        logs=root/mode
        rows[mode]=lane(src,install,logs,abi,mode)
        row=rows[mode]
        (root/"cleanup.json").write_text(json.dumps(rows,indent=2)+"\n")
        if row["timeout"] or not row["process_group_clean"] or not row["private_temp_removed"]:
            raise ValueError("MOUSE82_GATE: unknown cleanup/timeout; no next lane")
        if mode=="startup":
            req(row["rc"]==0,"startup failed; do not start matrix")
        # As original workflow, independent tracking still runs after a
        # completed semantic matrix failure, but cannot turn it green.
    req(hashes=={name:seal.sha(install/path) for name,path in (
        ("wine","bin/wine"),("wineserver","bin/wineserver"),
        ("winewayland","lib/wine/x86_64-unix/winewayland.so"))},"tested install changed")
    subprocess.run([sys.executable,str(HERE/"gate.py"),str(root),str(abi),str(src/"oracle.py")],
                   check=True,timeout=30)


if __name__=="__main__":main()
