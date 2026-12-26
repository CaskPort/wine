"""No preload/no verbose Wine logging: private native/PE compatibility gates."""
import hashlib
import json
import os
from pathlib import Path
import re
import selectors
import subprocess as sp
import sys
import tempfile
import time
import numpy as np

import capture
from capture import finish_lane,halt,wait_for
from metadata import inspect_metadata,inspect_latencies
from oracle import require
from rewind_capture import module_args,module_witness

BASE=Path(__file__).resolve().parent
NORMAL=((0,"fixed-close","trivial"),(0,"variable-close","trivial"))+tuple(
    (b,m,"trivial") for b in (32,64) for m in ("close","hold","prime"))
TRIALS=(("native-force",0,"force"),("native-rate",0,"rate"))+tuple(
    (f"pe{b}-{m}",b,m) for b in (32,64) for m in ("force","pause","reset","rate"))

def signal(frames,salt):
    rng=np.random.Generator(np.random.PCG64(0xa9d1+salt))
    x=rng.integers(-12000,12001,size=(frames,2),dtype=np.int16)
    x[x==0]=1
    return x.astype("<i2").tobytes()

def active(data):
    require(len(data)%4==0,"unaligned stereo capture")
    a=np.frombuffer(data,dtype="<i2").reshape(-1,2)
    return a[np.any(a!=0,axis=1)].astype("<i2").tobytes()

def active_match(data,expected,trace,need_gap=False):
    a=np.frombuffer(data,dtype="<i2").reshape(-1,2)
    nz=np.flatnonzero(np.any(a!=0,axis=1))
    observed=active(data)
    gap=int(nz[-1]-nz[0]+1-len(nz)) if len(nz) else 0
    trace.append(f"active_frames={len(observed)//4} expected_active_frames={len(expected)//4} internal_silent_frames={gap}")
    trace.append("active_sha256="+hashlib.sha256(observed).hexdigest())
    require(observed==expected,"ordered active PCM mismatch")
    require(not need_gap or gap>=480,"pause gap not observed")

def reset_match(data,first,second,trace):
    observed=active(data)
    # Unique marker and strict prefix ensure that no old stream data
    # follows the replacement. Reset may intentionally drop old suffix.
    marker=second[:1024]
    at=observed.find(marker)
    require(at>=4 and at%4==0 and observed.find(marker,at+4)<0,"reset renewed marker missing/ambiguous")
    trace.append(f"reset_old_prefix_frames={at//4} renewed_frames={(len(observed)-at)//4}")
    require(at<len(first) and observed[:at]==first[:at],"reset prior prefix not ordered/partial")
    require(observed[at:]==second,"reset renewed PCM mismatch/stale data")

class Pipe:
    def __init__(self,app):
        self.app=app
        self.sel=selectors.DefaultSelector()
        self.sel.register(app.stdout,selectors.EVENT_READ)
        self.buf=b""
    def line(self,pattern,timeout=12):
        deadline=time.monotonic()+timeout
        while b"\n" not in self.buf:
            left=deadline-time.monotonic()
            require(left>0 and self.sel.select(left),"player receipt timeout")
            more=os.read(self.app.stdout.fileno(),4096)
            require(more,"player stdout ended before receipt")
            self.buf+=more
            require(len(self.buf)<=8192,"player receipt oversize")
        line,self.buf=self.buf.split(b"\n",1)
        line=line.rstrip(b"\r").decode("ascii")
        m=re.fullmatch(pattern,line)
        require(m is not None,"invalid player receipt")
        return m,line
    def send(self,cmd):
        require(cmd in ("GO","CHECK","RESUME"),"invalid fixture command")
        self.app.stdin.write((cmd+"\n").encode());self.app.stdin.flush()
    def finish(self):
        require(not self.buf,"extra buffered player receipt")
        require(self.sel.select(2),"player stdout EOF unproven")
        require(not os.read(self.app.stdout.fileno(),1),"extra player output")
    def close(self):
        self.sel.close()

def run_lane(bits,mode,root,work,trace,reference):
    wine=root/"install68"
    driver=(wine/"lib/wine/x86_64-unix/winepulse.so").resolve()
    server=recorder=app=pipe=None
    net=work/"pulse.sock"
    env=dict(os.environ,HOME=str(work),XDG_RUNTIME_DIR=str(work),XDG_CONFIG_HOME=str(work/"cfg"),
             PULSE_SERVER="unix:"+str(net),WINEPREFIX=str(work/"prefix"),
             WINEDLLOVERRIDES="mscoree,mshtml=",WINEDEBUG="-all",
             WINELOADER=str(wine/"bin/wine"),WINESERVER=str(wine/"bin/wineserver"))
    for key in ("GH_TOKEN","GITHUB_TOKEN","PULSE_SOURCE","PULSE_SINK","PULSE_COOKIE","PULSE_RUNTIME_PATH",
                "PULSE_CLIENTCONFIG","DBUS_SESSION_BUS_ADDRESS","LD_PRELOAD","CASKPORT_PA_TRACE"):
        env.pop(key,None)
    def pactl(kind):
        return json.loads(sp.check_output(["pactl","-f","json","list",kind],env=env,
                                          timeout=3,stderr=sp.DEVNULL))
    def state():
        s=pactl("sinks")
        require(len(s)==1 and s[0]["name"]=="gate","unexpected sink state target")
        return s[0].get("state")
    def suspend(flag):
        sp.run(["pactl","suspend-sink","gate","1" if flag else "0"],env=env,
               stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=4,check=True)
        wait_for(lambda:(state()=="SUSPENDED")==flag,5,"actual sink suspension state unproven")
        trace.append("sink_suspended="+str(flag).lower())
    def route(rate,require_corked=False):
        entries=[]
        def locate():
            nonlocal entries
            entries=[i for i in pactl("sink-inputs") if i.get("sink")==sink]
            return len(entries)==1
        wait_for(locate,6,"single playback route unavailable")
        item=entries[0]
        pid=str(item.get("properties",{}).get("application.process.id",""))
        require(re.fullmatch("[1-9][0-9]*",pid),"invalid route identity")
        if bits:
            maps=Path(f"/proc/{pid}/maps").read_text()
            require(any(l.endswith(" "+str(driver)) for l in maps.splitlines()),"sealed winepulse route unproven")
        else: require(int(pid)==app.pid,"native route unproven")
        require(not item.get("mute",True),"route muted")
        if require_corked: require(item.get("corked") is True,"expected route not corked")
        row=inspect_metadata(item,True);row.update(inspect_latencies(item,"sink"))
        trace.append("playback "+" ".join(f"{k}={v}" for k,v in row.items()))
        # 44.1k lane is a separate reference: Wine may negotiate its
        # mixer rate instead, but actual output must match native reference.
        require(row["map"]=="front-left,front-right" and row["spec"].startswith("s16le_2ch_") and
                row["spec"] in (f"s16le_2ch_{rate}Hz","s16le_2ch_48000Hz"),"unexpected playback format")
        if rate==48000: require(row["same_rate_s16_stereo"]=="true" and
                               row["resample"] in ("trivial","unreported","copy"),"wrong same-rate method")
        elif not bits: require(row["spec"]=="s16le_2ch_44100Hz" and row["resample"]=="trivial",
                               "native rate reference unproven")
        trace.append("route="+("sealed-winepulse" if bits else "native-libpulse"))
        return item["index"]
    with (work/"debug.log").open("wb") as log,(work/"capture.pcm").open("wb") as raw:
        try:
            server=sp.Popen(["pulseaudio","--daemonize=no","--exit-idle-time=-1","--use-pid-file=no","--log-target=stderr",
                 "-n","--resample-method=trivial","-L",f"module-native-protocol-unix socket={net}",
                 "-L","module-null-sink "+module_args("disabled")],cwd=work,env=env,stdout=log,stderr=log)
            wait_for(net.is_socket,8,"private Pulse socket unavailable")
            wait_for(lambda:any(x["name"]=="gate" for x in pactl("sinks")),6,"private sink unavailable")
            ss=pactl("sinks");src=pactl("sources")
            require(len(ss)==len(src)==1 and ss[0]["name"]=="gate" and src[0]["name"]=="gate.monitor","unexpected audio routes")
            sink=ss[0]["index"];trace.append(module_witness(pactl("modules"),"disabled"))
            for label,item in (("sink",ss[0]),("monitor",src[0])):
                meta=inspect_metadata(item);trace.append(label+" "+" ".join(f"{k}={v}" for k,v in meta.items()))
                require(meta["same_rate_s16_stereo"]=="true","virtual format mismatch")
            if bits:
                (work/"unknown-server-state").touch(exist_ok=False)
                reg=r"HKCU\Software\Wine\Drivers"
                sp.run([wine/"bin/wine","reg","add",reg,"/v","Audio","/d","pulse","/f"],cwd=work,env=env,stdout=log,stderr=log,timeout=95,check=True)
                v=sp.check_output([wine/"bin/wine","reg","query",reg,"/v","Audio"],cwd=work,env=env,stderr=log,timeout=20)
                require(re.search(rb"(?i)\bAudio\s+REG_SZ\s+pulse\s*$",v),"audio registry readback")
            first=signal(44100,41) if mode=="rate" else signal(144000,11)
            second=signal(48000,52)
            (work/"stimulus.pcm").write_bytes(first)
            if bits and mode in ("rate","reset"): (work/"second.pcm").write_bytes(second)
            trace.append("payload_sha256="+hashlib.sha256(first).hexdigest())
            recorder=sp.Popen(["parec","--raw","--device=gate.monitor","--format=s16le","--rate=48000","--channels=2","--latency-msec=30"],
                              cwd=work,env=env,stdout=raw,stderr=log)
            wait_for(lambda:os.fstat(raw.fileno()).st_size>=48000,8,"no pre-roll")
            outs=pactl("source-outputs")
            require(len(outs)==1 and outs[0].get("source")==src[0]["index"] and
                    str(outs[0].get("properties",{}).get("application.process.id"))==str(recorder.pid),"monitor recorder unproven")
            meta=inspect_metadata(outs[0],True);trace.append("recorder "+" ".join(f"{k}={v}" for k,v in meta.items()))
            require(meta["same_rate_s16_stereo"]=="true","recorder format mismatch")
            require(not pactl("sink-inputs"),"playback before test launch")
            cmd=[wine/"bin/wine",BASE/f"pe_gate{bits}.exe",mode] if bits else [
                BASE/"native_gate","force" if mode=="force" else "reference","44100" if mode=="rate" else "48000"]
            app=sp.Popen(cmd,cwd=work,env=env,stdin=sp.PIPE,stdout=sp.PIPE,stderr=log)
            pipe=Pipe(app)
            rate=44100 if mode=="rate" else 48000
            ready=(rf"READY PE{bits} rate={rate} frames={len(first)//4} phase=0" if bits else
                   rf"READY NATIVE rate={rate} frames={len(first)//4}")
            _,line=pipe.line(ready);trace.append(line)
            first_index=route(rate)
            if mode=="force": suspend(True)
            pipe.send("GO")
            gate_ok=True
            if mode=="force":
                if not bits:
                    m,line=pipe.line(r"BLOCKED writable=0 submitted=([0-9]+) remaining=([0-9]+)")
                    trace.append(line)
                    n,rem=map(int,m.groups());require(0<=n<len(first) and rem>0 and n+rem==len(first),"native writable exhaustion unproven")
                    require(state()=="SUSPENDED","native sink suspension lost")
                else:
                    _,line=pipe.line("QUEUED");trace.append(line)
                    # Intentionally hold the test sink past payload duration;
                    # this is test stimulation, never a product completion sleep.
                    deadline=time.monotonic()+len(first)/(48000*4)+.5
                    while time.monotonic()<deadline:
                        require(state()=="SUSPENDED" and app.poll() is None,"suspended PE route lost")
                        time.sleep(.10)
                    pipe.send("CHECK")
                    m,line=pipe.line(r"SUSPENDED_PE samples=([0-9]+) done=([01])")
                    trace.append(line)
                    # Wine WINMM_GetPosition is played_frames submitted
                    # to its render client, not PA admission/consumption.
                    gate_ok=m[2]=="0" and 0<=int(m[1])<=len(first)//4
                    trace.append("waveout_position_is_logical_not_pa_consumption=true")
                require(not active((work/"capture.pcm").read_bytes()),"nonzero capture before actual resume")
                suspend(False);pipe.send("RESUME")
            elif mode=="pause" and bits:
                m,line=pipe.line(r"PAUSED samples=([0-9]+)");trace.append(line);pos=int(m[1])
                require(route(rate,True)==first_index,"paused route changed")
                time.sleep(.5);pipe.send("RESUME")
                m,line=pipe.line(r"PAUSE_OBSERVED samples=([0-9]+)");trace.append(line)
                gate_ok=int(m[1])==pos
            elif mode=="reset" and bits:
                m,line=pipe.line(r"RESET_DONE before=([0-9]+) after=([0-9]+)");trace.append(line)
                gate_ok=int(m[1])<len(first)//4 and int(m[2])==0
            if bits:
                done_frames=len(second)//4 if mode=="reset" else len(first)//4
                m,line=pipe.line(rf"DONE PE{bits} rate={rate} frames={done_frames} position=([0-9]+) phase=0",25)
                trace.append(line)
                gate_ok=gate_ok and int(m[1])==done_frames
                if mode=="rate":
                    _,line=pipe.line(rf"READY PE{bits} rate=48000 frames={len(second)//4} phase=1")
                    trace.append(line)
                    route(48000);pipe.send("GO")
                    m,line=pipe.line(rf"DONE PE{bits} rate=48000 frames={len(second)//4} position=([0-9]+) phase=1",20)
                    trace.append(line);gate_ok=gate_ok and int(m[1])==len(second)//4
            else:
                _,line=pipe.line(rf"DRAINED NATIVE submitted={len(first)} frames={len(first)//4} blocked={int(mode=='force')}",25)
                trace.append(line)
            app.wait(timeout=5);require(app.returncode==0,"player exit failure");pipe.finish()
            written=os.fstat(raw.fileno()).st_size
            wait_for(lambda:os.fstat(raw.fileno()).st_size>=written+2*48000,5,"no post-roll")
            require(server.poll() is None and recorder.poll() is None,"capture path exited")
            halt(recorder)
            data=(work/"capture.pcm").read_bytes()
            trace.append("capture_sha256="+hashlib.sha256(data).hexdigest())
            if not bits and mode=="rate":
                observed=active(data)
                require(len(observed)==48000*4,"native rate conversion frame count mismatch")
                trace.append("native_rate_reference_sha256="+hashlib.sha256(observed).hexdigest())
                return observed
            if mode=="reset" and bits: reset_match(data,first,second,trace)
            elif mode=="rate":
                require(reference is not None,"native rate reference unavailable")
                active_match(data,reference+second,trace)
            else: active_match(data,first,trace,need_gap=mode=="pause")
            require(gate_ok,"PE control position/early completion mismatch")
            return True
        finally:
            cleanup=True
            if pipe: pipe.close()
            for proc in (app,recorder):
                try: halt(proc)
                except (OSError,sp.TimeoutExpired): cleanup=False
            marker=work/"unknown-server-state"
            if marker.exists() or marker.is_symlink():
                try:
                    q=sp.run([sys.executable,"-B",str(BASE/"quiesce.py"),str(wine),str(work),str(work/"prefix"),
                              str(work/"prefix-quiescence.log")],cwd=work,env=env,stdout=log,stderr=log,timeout=95)
                    proved=q.returncode==0 and not marker.exists() and not marker.is_symlink()
                except (OSError,sp.TimeoutExpired): proved=False
                trace.append("prefix_cleanup="+("QUIESCED" if proved else "UNKNOWN"))
                cleanup=cleanup and proved
            try: halt(server)
            except (OSError,sp.TimeoutExpired): cleanup=False
            if cleanup:(work/"unknown-lane-state").unlink()
            require(cleanup,"private lane cleanup unknown")

def main():
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and os.environ.get("GITHUB_REPOSITORY")=="CaskPort/wine","runner scope")
    root=Path(os.environ["RUNNER_TEMP"])
    require(root.resolve()==root and root.is_dir(),"unsafe runner temp")
    # Old exact strict gate stays independent of new active-sequence tests.
    ok=capture.main(NORMAL,rewind="disabled")==0
    if list(root.glob("audio-fixture.*")):return 1
    native_force_ok=False;reference=None
    for name,bits,mode in TRIALS:
        trace=["lane="+name]
        if bits and ((mode=="force" and not native_force_ok) or (mode=="rate" and reference is None)):
            trace.append("NOT_VERIFIED prerequisite_native_control_failed");ok=False
        else:
            work=Path(tempfile.mkdtemp(dir=root,prefix="audio-fixture."))
            (work/"unknown-lane-state").touch(exist_ok=False)
            try:
                result=run_lane(bits,mode,root,work,trace,reference)
                if not bits and mode=="force":native_force_ok=True
                if not bits and mode=="rate":reference=result
                trace.append("PASS")
            except Exception as exc:
                reason=str(exc) if type(exc) is ValueError else type(exc).__name__
                trace.append("NOT_VERIFIED reason="+reason[:160]);ok=False
            safe=finish_lane(work,root)
            if not safe:
                trace.append("cleanup=UNKNOWN private_work_retained");ok=False
        (root/"results"/f"{name}-gate.log").write_text("\n".join(trace)+"\n")
        print("\n".join(trace),flush=True)
        if list(root.glob("audio-fixture.*")):return 1
    return 0 if ok else 1

if __name__=="__main__":raise SystemExit(main())
