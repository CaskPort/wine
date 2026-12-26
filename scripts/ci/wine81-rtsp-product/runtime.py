#!/usr/bin/env python3
"""Run exact pinned old RTSP observers against only the sealed #81 package."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time

import gate
import seal

HERE=Path(__file__).resolve().parent
HEADER="a66c04f9d28ed56de9722b390f12322b82de22ecb5cdaea066e9c78fa2319000"
CAP=1024*1024
OBS="24b97b6ac9629e4f218c98b06f08391c88792eb4"
OBS_FILES={
"probe.c":"95c98551835cf3a2ee85b533dd29baeabe4360ff",
"rtsp-server.c":"7b491c5a99b979cf41858aec97b4e65a452267f0",
"run.sh":"6f19680171ee9c48ea12fa2fccd0814bd237e700",
"stall/guest_protocol.py":"617efce0c65e158eba6f24d11cf6160f9229d658",
"stall/host_stall.py":"bdc770492d48f99553e1b18e2e5d11092b8e226f",
"stall/hosted_guest.py":"a5c648f17a9d7d9277244e5a3d1f74944a6c3f90",
"stall/project-result.py":"114a93ab0c190513c6e9979f2f9eee68b0fd0f69",
"stall/run-hosted.sh":"98c623fc1abd37099bc4e421c665d12046cf7581",
"stall/stall_oracle.py":"c820fe5bd2dcf66a76f0028652b0e6209fa7749e",
}
req=gate.req


def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],text=True,timeout=20).strip()


def observers(root):
    req(git(root,"rev-parse","HEAD")==OBS and not git(root,"status","--porcelain","--untracked-files=all"),
        "exact clean original observer checkout")
    src=root/"scripts/ci/wow64-rtsp-runtime"
    for name,blob in OBS_FILES.items():
        p=src/name
        req(p.is_file() and not p.is_symlink() and git(root,"hash-object",str(p))==blob,
            "exact observer blob "+name)
    return src


def group_exists(pgid):
    try:
        os.killpg(pgid,0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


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


def wait_group_clean(pgid,seconds=3):
    deadline=time.monotonic()+seconds
    while group_exists(pgid) and time.monotonic()<deadline:
        time.sleep(.1)
    return not group_exists(pgid)


def run_group(command,env,log,seconds):
    timed=False
    with log.open("xb") as f:
        p=subprocess.Popen(command,env=env,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,
                           start_new_session=True)
        try:
            deadline=time.monotonic()+seconds
            while p.poll() is None:
                if time.monotonic()>deadline or log.stat().st_size>CAP:
                    timed=True
                    terminate_group(p)
                    break
                time.sleep(.1)
            status=p.poll()
            # Direct success cannot hide a descendant retaining the process group.
            clean=wait_group_clean(p.pid)
            if not clean:
                terminate_group(p)
            if log.stat().st_size>CAP:
                timed=True
        except BaseException:
            terminate_group(p)
            raise
    return dict(rc=status,timeout=timed,group_clean=clean)


def root_scan(root):
    # Host-side root scan only checks exact disposable path in process cmdline
    # or cwd/exe; it doesn't print raw logs, unrelated commands, credentials or
    # proc environments. The old pinned run-hosted.sh additionally owns a PID
    # namespace per case, guaranteeing kernel teardown when init exits.
    p=subprocess.run(["sudo","-n","/usr/bin/python3","-I",str(HERE/"scan-owned.py"),str(root)],
                    check=False,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
    return p.returncode==0 and p.stdout==b"RTSP81_OWNED_ROOT_PROCESS_COUNT 0\n"


def extract(package,target,work,p):
    archive=package/seal.ARCHIVE
    req((package/"BUILD-INFO.txt").read_bytes()==seal.info(p) and
        (package/"SHA256SUMS").read_bytes()==seal.sums(p) and seal.sha(archive)==p["inner_sha256"],
        "exact inner package seal")
    data=work/"install.tar"
    subprocess.run(["zstd","-dq","-o",str(data),str(archive)],check=True,timeout=120)
    req(data.stat().st_size<4*1024**3,"install tar bound")
    target.mkdir(mode=0o700)
    with tarfile.open(data,"r:") as t:
        names=set()
        total=0
        for m in t:
            req(m.name not in names and (m.isfile() or m.isdir() or m.issym() or m.islnk()),"unsafe install tar type/duplicate")
            names.add(m.name)
            total+=m.size
            req(total<4*1024**3,"install expansion cap")
        t.extractall(target,filter="data")
    data.unlink()


def main():
    req(len(sys.argv)==5,"usage runtime.py PINS PACKAGE OBSERVER EVIDENCE")
    pins,package,obs,evidence=map(lambda x:Path(x).resolve(),sys.argv[1:])
    p=seal.validate_pins(json.loads(pins.read_text()))
    seal.consumer_context(os.environ,p)
    req(not any(k in os.environ for k in ("GH_TOKEN","GITHUB_TOKEN","ACTIONS_ID_TOKEN_REQUEST_TOKEN")),
        "runtime must not inherit authentication")
    record=json.loads((evidence/"archive-seal.json").read_text())
    req(record["merge"]==p["merge"] and record["run"]==p["run_id"] and record["inner"]==p["inner_sha256"]
        and record["boot_abi"]==[32,64],"missing real same-artifact boot seal")
    src=observers(obs)
    private=Path(tempfile.mkdtemp(dir=os.environ["RUNNER_TEMP"],prefix="rtsp81-private."))
    work=Path(tempfile.mkdtemp(dir=private,prefix="rtsp-runtime."))
    install=work/"install"
    rows={}
    cleanup=False
    try:
        extract(package,install,work,p)
        expected=("bin/wine","bin/wineserver","lib/wine/x86_64-unix/winedmo.so",
                  "lib/wine/x86_64-unix/ntdll.so","lib/wine/x86_64-unix/winex11.so",
                  "lib/wine/x86_64-windows/mfmediaengine.dll","include/wine/windows/mfmediaengine.h")
        for n in expected:
            req((install/n).is_file() and (install/n).resolve().is_relative_to(install),"missing install file "+n)
        header=seal.sha(install/expected[-1])
        req(header==HEADER,"exact previously tested generated mediaengine header")
        (evidence/"install-hashes.json").write_text(json.dumps({n:seal.sha(install/n) for n in expected},indent=2)+"\n")
        elf=subprocess.check_output(["readelf","-d",str(install/expected[2])],text=True,timeout=15)
        req("libavcodec.so.60" in elf and "libavformat.so.60" in elf,"FFmpeg ABI")
        (evidence/"elf.txt").write_text(elf)
        env={k:v for k,v in os.environ.items() if k not in {"GH_TOKEN","GITHUB_TOKEN","ACTIONS_ID_TOKEN_REQUEST_TOKEN",
                    "ACTIONS_ID_TOKEN_REQUEST_URL","DISPLAY","XAUTHORITY","WAYLAND_DISPLAY","WAYLAND_SOCKET",
                    "WINEPREFIX","WINELOADER","WINESERVER","WINEDLLPATH","WINEARCH"}}
        env["RUNNER_TEMP"]=str(private)
        env["PYTHONDONTWRITEBYTECODE"]="1"
        # Same pinned observer code, same deadlines and synthetic fixture.
        for mode,seconds in (("startup",255),("stall",200)):
            log=work/(mode+"-outer.log")
            row=run_group(["bash",str(src/"stall/run-hosted.sh"),str(work),mode],env,log,seconds)
            row["root_scan_clean"]=root_scan(private)
            rows[mode]=row
            (evidence/"lane-status.json").write_text(json.dumps(rows,indent=2)+"\n")
            text=log.read_text(errors="replace")
            if mode=="startup":
                lines=[s for s in text.splitlines() if s.startswith(("RTSP_RUNTIME_ISOLATION","RTSP_FIXTURE","RTSP_HOST_","RTSP_STALL_UNVERIFIED"))]
            else:
                lines=[s for s in text.splitlines() if s.startswith(("RTSP_STALL_HEADER_SHA256","RTSP_STALL_ISOLATION","RTSP_STALL_CASE","RTSP_STALL_UNVERIFIED","RTSP_STALL_PASS"))]
            req(len(lines)<=12 and all(len(s)<=180 for s in lines),"invalid projection limits")
            (evidence/(mode+".log")).write_text("\n".join(lines)+"\n")
            if not row["root_scan_clean"] or not row["group_clean"]:
                raise ValueError("RTSP81_GATE: unknown owned process cleanup; do not start another lane")
        gate.verify(evidence,header,final_cleanup=False)
        cleanup=root_scan(private)
        req(cleanup,"owned RTSP processes remaining")
        shutil.rmtree(private)
        req(not private.exists(),"private root retained")
        (evidence/"cleanup.json").write_text(json.dumps({"owned_root_scan_clean":True,"private_root_removed":True})+"\n")
        subprocess.run([sys.executable,str(HERE/"gate.py"),str(evidence),header],check=True,timeout=10)
    finally:
        # Preserve diagnostics if a process/cleanup is unknown; never globally
        # kill processes or delete workspace still in use.
        if private.exists():
            cleanup=root_scan(private)
            if cleanup:
                shutil.rmtree(private)
        (evidence/"cleanup.json").write_text(json.dumps({"owned_root_scan_clean":cleanup,
            "private_root_removed":not private.exists()})+"\n")


if __name__=="__main__":
    main()
