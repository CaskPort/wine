"""Four native-only suspension/monitor/disconnect controls, no Wine."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile
import numpy as np

from capture import finish_lane,halt,wait_for
from metadata import inspect_metadata,inspect_latencies
from oracle import require
from rewind_capture import module_args,module_witness
from runtime_gate import Pipe,signal,active

BASE=Path(__file__).resolve().parent
TRIALS=("reference","force","force-hold","force-prewarm")

class NativePipe(Pipe):
    def send(self,cmd):
        require(cmd in ("GO","RESUME","DISCONNECT"),"invalid native fixture command")
        self.app.stdin.write((cmd+"\n").encode());self.app.stdin.flush()

def alignment(data,expected,trace):
    require(len(data)%4==len(expected)%4==0 and bool(expected),"unaligned/empty PCM")
    raw=np.frombuffer(data,dtype="<u4")
    obs=np.frombuffer(active(data),dtype="<u4")
    exp=np.frombuffer(expected,dtype="<u4")
    # Independent exact sequence witness, not a tolerance or recovery crop.
    # The source has no zero frames. All-zero monitor intermissions are
    # counted, not confused with expected nonzero samples.
    positions=np.flatnonzero(raw!=0)
    gap=int(positions[-1]-positions[0]+1-len(positions)) if len(positions) else 0
    n,m=len(exp),len(obs);common=min(n,m)
    mismatch=np.flatnonzero(exp[:common]!=obs[:common])
    prefix=int(mismatch[0]) if len(mismatch) else common
    back=np.flatnonzero(exp[::-1][:common]!=obs[::-1][:common])
    suffix=int(back[0]) if len(back) else common
    kind="unknown";first=last="unknown"
    if n==m and prefix==n:kind="exact";first=last="none"
    elif 0<m<n:
        # Distinguish a unique single removed segment, including edges.
        # Ambiguous repeated/overlapping matches remain unknown.
        if prefix==m and suffix==0:kind="tail";first=m;last=n-1
        elif suffix==m and prefix==0:kind="leading";first=0;last=n-m-1
        elif 0<prefix<m and 0<suffix<m and prefix+suffix==m:
            kind="contiguous_internal";first=prefix;last=n-suffix-1
    trace.append(f"active_frames={m} expected_active_frames={n} internal_silent_frames={gap}")
    trace.append("active_sha256="+hashlib.sha256(obs.tobytes()).hexdigest())
    trace.append(f"exact_prefix_frames={prefix} exact_suffix_frames={suffix} "
                 f"missing_frames={max(0,n-m)} extra_frames={max(0,m-n)} "
                 f"single_missing_segment={kind} first_missing_index={first} last_missing_index={last}")
    require(n==m and prefix==n,"ordered active PCM mismatch")
    # Suspension is entirely before playback in these lanes, so no
    # deliberately inserted mid-payload silent intervals are expected.
    require(gap==0,"unexpected silent gap within exact active PCM")

def run_lane(mode,root,work,trace):
    server=recorder=app=pipe=None
    net=work/"pulse.sock"
    env=dict(os.environ,HOME=str(work),XDG_RUNTIME_DIR=str(work),XDG_CONFIG_HOME=str(work/"cfg"),
             PULSE_SERVER="unix:"+str(net))
    for key in ("GH_TOKEN","GITHUB_TOKEN","PULSE_SOURCE","PULSE_SINK","PULSE_COOKIE","PULSE_RUNTIME_PATH",
                "PULSE_CLIENTCONFIG","DBUS_SESSION_BUS_ADDRESS","LD_PRELOAD","CASKPORT_PA_TRACE",
                "WINEPREFIX","WINELOADER","WINESERVER","DISPLAY","WAYLAND_DISPLAY","WAYLAND_SOCKET","XAUTHORITY"):
        env.pop(key,None)
    def pactl(kind):
        return json.loads(sp.check_output(["pactl","-f","json","list",kind],env=env,
                                          timeout=3,stderr=sp.DEVNULL))
    def states():
        sk=pactl("sinks");src=pactl("sources")
        require(len(sk)==len(src)==1 and sk[0]["name"]=="gate" and src[0]["name"]=="gate.monitor","unexpected virtual route")
        return sk[0],src[0]
    def suspend(flag):
        sp.run(["pactl","suspend-sink","gate","1" if flag else "0"],env=env,
               stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=4,check=True)
        wait_for(lambda:(states()[0].get("state")=="SUSPENDED")==flag,5,"actual suspension unproven")
        trace.append("sink_suspended="+str(flag).lower())
    def route(index=None,corked=None):
        entries=[i for i in pactl("sink-inputs") if i.get("sink")==sink]
        require(len(entries)==1,"single native playback route unproven")
        item=entries[0]
        require(str(item.get("properties",{}).get("application.process.id"))==str(app.pid),"native playback PID mismatch")
        if index is not None:require(item.get("index")==index,"native playback route changed")
        if corked is not None: require(item.get("corked") is corked,"native playback cork witness mismatch")
        require(not item.get("mute",True),"native playback muted")
        meta=inspect_metadata(item,True);meta.update(inspect_latencies(item,"sink"))
        trace.append("playback "+" ".join(f"{k}={v}" for k,v in meta.items()))
        require(meta["same_rate_s16_stereo"]=="true" and meta["resample"]=="trivial","native format/method mismatch")
        return item["index"]
    def recorder_witness():
        outs=pactl("source-outputs")
        require(len(outs)==1 and outs[0].get("source")==source and
                str(outs[0].get("properties",{}).get("application.process.id"))==str(recorder.pid),
                "monitor recorder unproven")
        meta=inspect_metadata(outs[0],True);meta.update(inspect_latencies(outs[0],"source"))
        trace.append("recorder "+" ".join(f"{k}={v}" for k,v in meta.items()))
        require(meta["same_rate_s16_stereo"]=="true" and meta["resample"] in ("unreported","copy"),"monitor format/method mismatch")
    with (work/"debug.log").open("wb") as log,(work/"capture.pcm").open("wb") as raw:
        def captured():return os.fstat(raw.fileno()).st_size
        def alive():
            return server.poll() is None and recorder.poll() is None
        def progress(label,baseline):
            wait_for(lambda:captured()>=baseline+96000,6,"independent monitor progress unproven")
            require(alive(),"capture path exited")
            recorder_witness()
            trace.append(f"{label}_baseline_bytes={baseline} {label}_observed_bytes={captured()} "
                         f"{label}_delta_bytes={captured()-baseline}")
        try:
            server=sp.Popen(["pulseaudio","--daemonize=no","--exit-idle-time=-1","--use-pid-file=no","--log-target=stderr",
               "-n","--resample-method=trivial","-L",f"module-native-protocol-unix socket={net}",
               "-L","module-null-sink "+module_args("disabled")],cwd=work,env=env,stdout=log,stderr=log)
            wait_for(net.is_socket,8,"private Pulse socket unavailable")
            wait_for(lambda:any(x["name"]=="gate" for x in pactl("sinks")),6,"private sink unavailable")
            sk,src=states();sink=sk["index"];source=src["index"]
            trace.append(module_witness(pactl("modules"),"disabled"))
            for label,item in (("sink",sk),("monitor",src)):
                meta=inspect_metadata(item)
                trace.append(label+" "+" ".join(f"{k}={v}" for k,v in meta.items()))
                require(meta["same_rate_s16_stereo"]=="true","virtual format mismatch")
            expected=signal(144000,11)
            require(hashlib.sha256(expected).hexdigest()=="3b7f1224f2f4077f43293ae63fb332cb710437eea9bcdffe80223c1863e4a453",
                    "previous native stimulus hash mismatch")
            (work/"stimulus.pcm").write_bytes(expected)
            trace.append("payload_sha256="+hashlib.sha256(expected).hexdigest())
            recorder=sp.Popen(["parec","--raw","--device=gate.monitor","--format=s16le","--rate=48000","--channels=2","--latency-msec=30"],
                              cwd=work,env=env,stdout=raw,stderr=log)
            wait_for(lambda:captured()>=48000,8,"no pre-roll")
            recorder_witness();require(not pactl("sink-inputs"),"playback before test launch")
            app=sp.Popen([BASE/"native_resume_gate",mode],cwd=work,env=env,stdin=sp.PIPE,stdout=sp.PIPE,stderr=log)
            pipe=NativePipe(app)
            _,line=pipe.line("READY NATIVE rate=48000 frames=144000");trace.append(line)
            index=route(corked=True)
            force=mode!="reference"
            if force:suspend(True)
            pipe.send("GO")
            if force:
                m,line=pipe.line(r"BLOCKED writable=0 submitted=([0-9]+) remaining=([0-9]+)")
                trace.append(line)
                n,rem=map(int,m.groups())
                require(0<=n<len(expected) and rem>0 and n+rem==len(expected),"native writable exhaustion unproven")
                require(states()[0].get("state")=="SUSPENDED","actual sink suspension lost")
                require(not active((work/"capture.pcm").read_bytes()),"nonzero capture before resume")
                if mode=="force-prewarm":
                    _,line=pipe.line("CORKED NATIVE");trace.append(line);route(index,corked=True)
                    suspend(False)
                    base=captured()
                    progress("prewarm",base)
                    sk,src=states()
                    require(sk.get("state")!="SUSPENDED" and src.get("state")!="SUSPENDED","monitor still suspended")
                    route(index,corked=True)
                    require(not active((work/"capture.pcm").read_bytes()),"unexpected prewarm audio")
                    pipe.send("RESUME")
                    _,line=pipe.line("UNCORKED NATIVE");trace.append(line)
                else:
                    suspend(False);pipe.send("RESUME")
            _,line=pipe.line(rf"DRAINED NATIVE submitted={len(expected)} frames=144000 blocked={int(force)}",25);trace.append(line)
            if mode=="force-hold":
                # Explicitly hold the same proven native stream open after
                # actual drain callback until capture advances. No product
                # timing or fixed playback sleep; positive witness only.
                route(index)
                base=captured()
                progress("post_drain_hold",base)
                route(index)
                pipe.send("DISCONNECT")
            _,line=pipe.line("DISCONNECTED NATIVE");trace.append(line)
            app.wait(timeout=5);require(app.returncode==0,"native player failed");pipe.finish()
            progress("post_disconnect",captured())
            require(not pactl("sink-inputs"),"native stream remains after disconnect")
            halt(recorder)
            data=(work/"capture.pcm").read_bytes()
            trace.append("capture_sha256="+hashlib.sha256(data).hexdigest())
            alignment(data,expected,trace)
        finally:
            cleanup=True
            if pipe:pipe.close()
            for proc in (app,recorder,server):
                try:halt(proc)
                except (OSError,sp.TimeoutExpired):cleanup=False
            if cleanup:(work/"unknown-lane-state").unlink()
            require(cleanup,"native lane cleanup unknown")

def main():
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and os.environ.get("GITHUB_REPOSITORY")=="CaskPort/wine","runner scope")
    root=Path(os.environ["RUNNER_TEMP"])
    require(root.resolve()==root and root.is_dir(),"unsafe runner temp")
    ok=True
    for mode in TRIALS:
        trace=["lane="+mode]
        work=Path(tempfile.mkdtemp(dir=root,prefix="audio-fixture."))
        (work/"unknown-lane-state").touch(exist_ok=False)
        try:
            run_lane(mode,root,work,trace);trace.append("PASS")
        except Exception as exc:
            reason=str(exc) if type(exc) is ValueError else type(exc).__name__
            trace.append("NOT_VERIFIED reason="+reason[:160]);ok=False
        safe=finish_lane(work,root)
        if not safe:trace.append("cleanup=UNKNOWN private_work_retained");ok=False
        print("\n".join(trace),flush=True)
        (root/"results"/f"{mode}-native-resume.log").write_text("\n".join(trace)+"\n")
        if not safe:return 1
    return 0 if ok else 1

if __name__=="__main__":raise SystemExit(main())
