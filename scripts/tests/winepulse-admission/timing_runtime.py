"""Direct WASAPI terminal Stop/Reset versus independently witnessed monitor completion."""
import hashlib,json,os,re,subprocess as sp,sys,tempfile,time
from pathlib import Path
from capture import finish_lane,halt,wait_for
from metadata import inspect_metadata,inspect_latencies
from oracle import require
from rewind_capture import module_args,module_witness
from runtime_gate import Pipe,signal,active
from native_resume import alignment,run_lane as native_lane
from timing_receipt import parse,report

BASE=Path(__file__).resolve().parent
NATIVE=("reference","force-prewarm")
PE=tuple((b,m) for b in (32,64) for m in ("immediate","monitor-hold","trace-immediate","trace-monitor-hold"))

def run_pe(bits,mode,root,work,trace):
    require(mode in ("immediate","monitor-hold","trace-immediate","trace-monitor-hold"),"invalid direct WASAPI mode")
    traced=mode.startswith("trace-")
    if traced:mode=mode[6:]
    wine=root/"install68";driver=(wine/"lib/wine/x86_64-unix/winepulse.so").resolve()
    net=work/"pulse.sock";server=recorder=app=pipe=None
    env=dict(os.environ,HOME=str(work),XDG_RUNTIME_DIR=str(work),XDG_CONFIG_HOME=str(work/"cfg"),
        PULSE_SERVER="unix:"+str(net),WINEPREFIX=str(work/"prefix"),WINEDLLOVERRIDES="mscoree,mshtml=",
        WINEDEBUG="-all",WINELOADER=str(wine/"bin/wine"),WINESERVER=str(wine/"bin/wineserver"))
    for k in ("GH_TOKEN","GITHUB_TOKEN","PULSE_SOURCE","PULSE_SINK","PULSE_COOKIE","PULSE_RUNTIME_PATH",
        "PULSE_CLIENTCONFIG","DBUS_SESSION_BUS_ADDRESS","LD_PRELOAD","CASKPORT_PA_TRACE","CASKPORT_TIMING_RECEIPT"):
        env.pop(k,None)
    if traced:env["CASKPORT_TIMING_RECEIPT"]="1"
    def pactl(kind):
        return json.loads(sp.check_output(["pactl","-f","json","list",kind],env=env,timeout=3,stderr=sp.DEVNULL))
    def states():
        sk=pactl("sinks");src=pactl("sources")
        require(len(sk)==len(src)==1 and sk[0]["name"]=="gate" and src[0]["name"]=="gate.monitor","unexpected virtual route")
        return sk[0],src[0]
    def suspend(flag):
        sp.run(["pactl","suspend-sink","gate","1" if flag else "0"],env=env,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=4,check=True)
        wait_for(lambda:(states()[0].get("state")=="SUSPENDED")==flag,5,"actual suspension unproven")
        trace.append("sink_suspended="+str(flag).lower())
    def route(index=None,corked=None):
        entries=[]
        def locate():
            nonlocal entries
            entries=[i for i in pactl("sink-inputs") if i.get("sink")==sink]
            return len(entries)==1
        wait_for(locate,5,"single PE playback route unproven")
        item=entries[0];pid=str(item.get("properties",{}).get("application.process.id",""))
        require(re.fullmatch("[1-9][0-9]*",pid),"invalid playback identity")
        maps=Path(f"/proc/{pid}/maps").read_text()
        require(any(l.endswith(" "+str(driver)) for l in maps.splitlines()),"sealed winepulse route unproven")
        if index is not None:require((pid,item.get("index"))==index,"PE route changed")
        if corked is not None:require(item.get("corked") is corked,"PE cork witness mismatch")
        require(not item.get("mute",True),"PE stream muted")
        meta=inspect_metadata(item,True);meta.update(inspect_latencies(item,"sink"))
        trace.append("playback "+" ".join(f"{k}={v}" for k,v in meta.items()))
        require(meta["same_rate_s16_stereo"]=="true" and meta["resample"]=="trivial","PE format/method mismatch")
        return pid,item["index"]
    def recorder_witness():
        outs=pactl("source-outputs")
        require(len(outs)==1 and outs[0].get("source")==source and
                str(outs[0].get("properties",{}).get("application.process.id"))==str(recorder.pid),"recorder route unproven")
        meta=inspect_metadata(outs[0],True);meta.update(inspect_latencies(outs[0],"source"))
        trace.append("recorder "+" ".join(f"{k}={v}" for k,v in meta.items()))
        require(meta["same_rate_s16_stereo"]=="true" and meta["resample"] in ("unreported","copy"),"recorder format/method mismatch")
    with (work/"debug.log").open("wb") as log,(work/"capture.pcm").open("wb") as raw:
        def captured():return os.fstat(raw.fileno()).st_size
        def progress(label,base):
            wait_for(lambda:captured()>=base+96000,6,"independent monitor progress unproven")
            require(server.poll() is None and recorder.poll() is None,"capture path exited")
            recorder_witness();trace.append(f"{label}_baseline_bytes={base} {label}_observed_bytes={captured()} {label}_delta_bytes={captured()-base}")
        try:
            server=sp.Popen(["pulseaudio","--daemonize=no","--exit-idle-time=-1","--use-pid-file=no","--log-target=stderr",
                "-n","--resample-method=trivial","-L",f"module-native-protocol-unix socket={net}",
                "-L","module-null-sink "+module_args("disabled")],cwd=work,env=env,stdout=log,stderr=log)
            wait_for(net.is_socket,8,"private PA socket unavailable")
            wait_for(lambda:any(i["name"]=="gate" for i in pactl("sinks")),6,"private sink unavailable")
            sk,src=states();sink=sk["index"];source=src["index"];trace.append(module_witness(pactl("modules"),"disabled"))
            for label,item in (("sink",sk),("monitor",src)):
                meta=inspect_metadata(item);trace.append(label+" "+" ".join(f"{k}={v}" for k,v in meta.items()))
                require(meta["same_rate_s16_stereo"]=="true","virtual format mismatch")
            (work/"unknown-server-state").touch(exist_ok=False)
            reg=r"HKCU\Software\Wine\Drivers"
            sp.run([wine/"bin/wine","reg","add",reg,"/v","Audio","/d","pulse","/f"],cwd=work,env=env,stdout=log,stderr=log,timeout=95,check=True)
            v=sp.check_output([wine/"bin/wine","reg","query",reg,"/v","Audio"],cwd=work,env=env,stderr=log,timeout=20)
            require(re.search(rb"(?i)\bAudio\s+REG_SZ\s+pulse\s*$",v),"audio registry readback")
            expected=signal(144000,11)
            require(hashlib.sha256(expected).hexdigest()=="3b7f1224f2f4077f43293ae63fb332cb710437eea9bcdffe80223c1863e4a453","payload hash mismatch")
            (work/"stimulus.pcm").write_bytes(expected);trace.append("payload_sha256="+hashlib.sha256(expected).hexdigest())
            recorder=sp.Popen(["parec","--raw","--device=gate.monitor","--format=s16le","--rate=48000","--channels=2","--latency-msec=30"],
                cwd=work,env=env,stdout=raw,stderr=log)
            wait_for(lambda:captured()>=48000,8,"no pre-roll");recorder_witness()
            require(not pactl("sink-inputs"),"playback before launch")
            cmd=[wine/"bin/wine",BASE/f"wasapi_terminal{bits}.exe",mode]
            app=sp.Popen(cmd,cwd=work,env=env,stdin=sp.PIPE,stdout=sp.PIPE,stderr=log)
            pipe=Pipe(app)
            m,line=pipe.line(rf"READY PE{bits} rate=48000 frames=144000 buffer=([0-9]+) frequency=192000");trace.append(line)
            buffer=int(m[1]);require(0<buffer<=144000,"invalid actual WASAPI buffer")
            index=route();suspend(True);pipe.send("GO")
            _,line=pipe.line("QUEUED");trace.append(line)
            deadline=time.monotonic()+3.5
            while time.monotonic()<deadline:
                require(states()[0].get("state")=="SUSPENDED" and app.poll() is None,"suspended PE route lost")
                time.sleep(.10)
            pipe.send("CHECK")
            m,line=pipe.line(r"SUSPENDED_PE bytes=([0-9]+) padding=([0-9]+) submitted=([0-9]+)");trace.append(line)
            pos,pad,submitted=map(int,m.groups())
            require(0<=pos<=submitted*4 and 0<=pad<=buffer and 0<submitted<144000,
                    "actual direct render backpressure not established")
            trace.append("wasapi_position_is_logical_not_pa_consumption=true")
            route(index)
            require(not active((work/"capture.pcm").read_bytes()),"nonzero capture before resume")
            m,line=pipe.line(r"PAUSED_PE bytes=([0-9]+)");trace.append(line)
            pos=int(m[1]);gate_ok=0<=pos<=submitted*4
            route(index,corked=True);suspend(False);base=captured()
            progress("prewarm",base)
            sk,src=states()
            require(sk.get("state")!="SUSPENDED" and src.get("state")!="SUSPENDED","monitor still suspended")
            route(index,corked=True)
            require(not active((work/"capture.pcm").read_bytes()),"unexpected prewarm audio")
            pipe.send("RESUME")
            m,line=pipe.line(r"PAUSE_OBSERVED bytes=([0-9]+)");trace.append(line)
            gate_ok=gate_ok and int(m[1])==pos
            _,line=pipe.line("RESTARTED_PE");trace.append(line)
            try:route(index,corked=False)
            except (ValueError,OSError,sp.CalledProcessError,sp.TimeoutExpired):
                trace.append("restart_route_unproven=true");gate_ok=False
            _,line=pipe.line(r"CLOCK_COMPLETE bytes=576000 padding=0 submitted=144000",25);trace.append(line)
            if mode=="monitor-hold":
                # The fixture remains running, not paused or padded. The
                # independent monitor must deliver the literal full sequence.
                # Never take a trimmed or recovered subsequence as a pass.
                route(index,corked=False);recorder_witness()
                before=(work/"capture.pcm").read_bytes()
                before_active=active(before)
                trace.append(f"at_clock_receipt_active_frames={len(before_active)//4} at_clock_receipt_active_sha256="+hashlib.sha256(before_active).hexdigest())
                def complete():
                    data=(work/"capture.pcm").read_bytes()
                    return len(data)%4==0 and len(active(data))>=len(expected)
                wait_for(complete,5,"full active monitor sequence not observed while held")
                require(server.poll() is None and recorder.poll() is None and app.poll() is None,"hold path exited")
                route(index,corked=False);recorder_witness()
                alignment((work/"capture.pcm").read_bytes(),expected,trace)
                trace.append("held_complete_before_stop=true")
                pipe.send("RESUME")
            _,line=pipe.line("STOP_RESET_RELEASED bytes=0 padding=0",10);trace.append(line)
            app.wait(timeout=5);require(app.returncode==0,"PE player failed");pipe.finish()
            # Dump emitted by exact installed driver only after disconnect;
            # never upload debug log, file paths, prefixes or PCM.
            rawlog=work/"debug.log"
            require(rawlog.stat().st_size<=1024*1024,"timing debug log over bound")
            logtext=rawlog.read_text(errors="replace")
            timing_ok=True
            if traced:
                trace.append(f"timing_route_pid={index[0]} index={index[1]}")
                try:report(parse(logtext,index[0],index[1]),trace)
                except ValueError as err:
                    trace.append("timing_unverified="+str(err));timing_ok=False
            else:
                timing_ok=not any(l.startswith("CASKPORT_TIMING ") for l in logtext.splitlines())
                trace.append("disabled_trace_absent="+str(timing_ok).lower())
            progress("post_close",captured())
            halt(recorder)
            data=(work/"capture.pcm").read_bytes();trace.append("capture_sha256="+hashlib.sha256(data).hexdigest())
            alignment(data,expected,trace)
            require(gate_ok and timing_ok,"PE route/pause position or timing receipt mismatch")
        finally:
            clean=True
            if pipe:pipe.close()
            for proc in (app,recorder):
                try:halt(proc)
                except (OSError,sp.TimeoutExpired):clean=False
            marker=work/"unknown-server-state"
            if marker.exists() or marker.is_symlink():
                try:
                    q=sp.run([sys.executable,"-B",str(BASE/"quiesce.py"),str(wine),str(work),str(work/"prefix"),
                          str(work/"prefix-quiescence.log")],cwd=work,env=env,stdout=log,stderr=log,timeout=95)
                    proved=q.returncode==0 and not marker.exists() and not marker.is_symlink()
                except (OSError,sp.TimeoutExpired):proved=False
                trace.append("prefix_cleanup="+("QUIESCED" if proved else "UNKNOWN"));clean=clean and proved
            try:halt(server)
            except (OSError,sp.TimeoutExpired):clean=False
            if clean:(work/"unknown-lane-state").unlink()
            require(clean,"PE lane cleanup unknown")

def main():
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and os.environ.get("GITHUB_REPOSITORY")=="CaskPort/wine","runner scope")
    root=Path(os.environ["RUNNER_TEMP"]);require(root.resolve()==root and root.is_dir(),"unsafe runner temp")
    outcomes={};ok=True
    for bits,mode in [(0,m) for m in NATIVE]+list(PE):
        name=("native-" if bits==0 else f"pe{bits}-")+mode
        trace=["lane="+name]
        prereq=not bits or (outcomes.get("native-reference",False) and outcomes.get("native-force-prewarm",False))
        if not prereq:
            trace.append("NOT_VERIFIED prerequisite_native_control_failed");passed=False;safe=True
        else:
            work=Path(tempfile.mkdtemp(dir=root,prefix="audio-fixture."))
            (work/"unknown-lane-state").touch(exist_ok=False)
            try:
                if bits:run_pe(bits,mode,root,work,trace)
                else:native_lane(mode,root,work,trace)
                trace.append("PASS");passed=True
            except Exception as exc:
                reason=str(exc) if type(exc) is ValueError else type(exc).__name__
                trace.append("NOT_VERIFIED reason="+reason[:160]);passed=False
            safe=finish_lane(work,root)
            if not safe:trace.append("cleanup=UNKNOWN private_work_retained");passed=False
        outcomes[name]=passed;ok=ok and passed
        (root/"results"/f"{name}-timing-witness.log").write_text("\n".join(trace)+"\n")
        print("\n".join(trace),flush=True)
        if not safe:return 1
    return 0 if ok else 1

if __name__=="__main__":raise SystemExit(main())
