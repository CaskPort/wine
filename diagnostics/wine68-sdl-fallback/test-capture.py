#!/usr/bin/env python3
"""Real direct-child, inherited-pipe, overflow and unrelated write controls."""
import json,pathlib,subprocess,sys,tempfile,time
capture=pathlib.Path(__file__).with_name("capture.py").resolve()
def command(dest,cap,limit,post,*args):
    return [sys.executable,str(capture),str(dest),str(cap),str(limit),str(post),"--",sys.executable,"-c",*args]
def status(dest):
    return json.loads(dest.with_name(dest.name+".status").read_text())
with tempfile.TemporaryDirectory() as tmp:
    p=pathlib.Path(tmp)
    for i,count,cap,rc in [(0,0,32,0),(1,32,32,0),(2,33,32,98),(3,200000,70000,98)]:
        dest=p/f"case{i}"
        s=subprocess.run(command(dest,cap,5,1,"import sys;sys.stdout.buffer.write(b'x'*int(sys.argv[1]))",str(count)),capture_output=True)
        assert s.returncode==rc and dest.read_bytes()==b"x"*min(count,cap)
        info=status(dest);assert info["producer_exit"]==0 and info["overflow"]==(rc!=0)
    dest=p/"nonzero"
    s=subprocess.run(command(dest,65536,5,1,"import sys;print('complete');sys.exit(7)"))
    assert s.returncode==7 and status(dest)["producer_exit"]==7 and status(dest)["capture_complete"]
    # Actual producer writes a large unrelated file even when log cap overflows.
    dest=p/"stream"; unrelated=p/"prefix-file"
    s=subprocess.run(command(dest,65536,5,1,"import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes(b'x'*(17*1024*1024)); sys.stdout.buffer.write(b'y'*(2*1024*1024))",str(unrelated)))
    assert s.returncode==98 and status(dest)["producer_exit"]==0 and status(dest)["overflow"]
    assert unrelated.stat().st_size==17*1024*1024 and dest.stat().st_size==65536
    # A real detached descendant holds inherited stdout after direct exit.
    dest=p/"retained"; t=time.monotonic()
    script="import subprocess,sys;subprocess.Popen([sys.executable,'-c','import time;time.sleep(4)']);print('direct');sys.exit(7)"
    s=subprocess.run(command(dest,65536,5,.5,script),capture_output=True)
    assert s.returncode==98 and time.monotonic()-t<3
    info=status(dest);assert info["producer_exit"]==7 and info["retained_pipe"] and not info["capture_complete"]
    assert json.loads(dest.with_name(dest.name+".exit").read_text())["producer_raw"]==7
    # In the normal pattern, caller observes direct exit and releases an owned
    # descendant; capture keeps draining until actual EOF, preserving late output.
    dest=p/"released";release=p/"release"
    child="import pathlib,sys,time;p=pathlib.Path(sys.argv[1]); deadline=time.monotonic()+4\nwhile not p.exists() and time.monotonic()<deadline: time.sleep(.02)\nprint('descendant done')"
    script="import subprocess,sys;subprocess.Popen([sys.executable,'-c',sys.argv[1],sys.argv[2]]);print('direct done')"
    proc=subprocess.Popen(command(dest,65536,5,3,script,child,str(release)),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    deadline=time.monotonic()+2
    while not dest.with_name(dest.name+".exit").exists() and time.monotonic()<deadline:time.sleep(.02)
    assert dest.with_name(dest.name+".exit").exists() and proc.poll() is None
    release.touch();assert proc.wait(timeout=3)==0
    assert b"direct done" in dest.read_bytes() and b"descendant done" in dest.read_bytes()
    assert status(dest)["capture_complete"] and not status(dest)["retained_pipe"]
    dest=p/"timeout"
    s=subprocess.run(command(dest,65536,.3,1,"import time;time.sleep(10)"),capture_output=True)
    assert s.returncode==98 and status(dest)["direct_timeout"]
    dest=p/"timeout-wrapper"
    s=subprocess.run([sys.executable,str(capture),str(dest),"65536","5","1","--","timeout","0.2",sys.executable,"-c","import time;time.sleep(5)"],capture_output=True)
    assert s.returncode==124 and status(dest)["producer_exit"]==124 and status(dest)["timeout_wrapper_exit"]
print("SDL_CAPTURE_SELFTEST_PASS 10 controls; direct exit retained, inherited pipes bounded, unrelated writes unrestricted")
