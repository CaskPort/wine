"""Exact forced Pause/prewarm matched header arrangements; no rebuild."""
import hashlib,json,os,re,subprocess as sp,sys,tempfile,time
from pathlib import Path
from capture import finish_lane,halt,wait_for
from metadata import inspect_metadata,inspect_latencies
from oracle import require
from rewind_capture import module_args,module_witness
from runtime_gate import Pipe,signal,active
from native_resume import alignment,NativePipe
from tail_headers import layout
from pe_force_replay import run_pe as event_control

BASE=Path(__file__).resolve().parent
NATIVE=("single","single-tail")
PE=tuple((b,m) for b in (32,64) for m in ("event-single","single","single-tail","two-tail"))

def payload(mode):
    headers,first,second,frames=layout(mode)
    audible=signal(144000,11);guard=bytes(9600*4)
    require(hashlib.sha256(audible).hexdigest()=="3b7f1224f2f4077f43293ae63fb332cb710437eea9bcdffe80223c1863e4a453",
            "prior forced stimulus hash mismatch")
    submitted=audible+(guard if mode!="single" else b"")
    require(len(submitted)==frames*4 and first+second==frames,"header payload length")
    return audible,guard,submitted

def native_lane(mode,root,work,trace):
    audible,guard,expected=payload(mode);frames=len(expected)//4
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
            (work/"stimulus.pcm").write_bytes(expected)
            trace.append("payload_sha256="+hashlib.sha256(expected).hexdigest())
            recorder=sp.Popen(["parec","--raw","--device=gate.monitor","--format=s16le","--rate=48000","--channels=2","--latency-msec=30"],
                              cwd=work,env=env,stdout=raw,stderr=log)
            wait_for(lambda:captured()>=48000,8,"no pre-roll")
            recorder_witness();require(not pactl("sink-inputs"),"playback before test launch")
            app=sp.Popen([BASE/"native_resume_gate","force-prewarm"],cwd=work,env=env,stdin=sp.PIPE,stdout=sp.PIPE,stderr=log)
            pipe=NativePipe(app)
            _,line=pipe.line(rf"READY NATIVE rate=48000 frames={frames}");trace.append(line)
            index=route(corked=True)
            force=True
            if force:suspend(True)
            pipe.send("GO")
            if force:
                m,line=pipe.line(r"BLOCKED writable=0 submitted=([0-9]+) remaining=([0-9]+)")
                trace.append(line)
                n,rem=map(int,m.groups())
                require(0<=n<len(expected) and rem>0 and n+rem==len(expected),"native writable exhaustion unproven")
                require(states()[0].get("state")=="SUSPENDED","actual sink suspension lost")
                require(not active((work/"capture.pcm").read_bytes()),"nonzero capture before resume")
                if force:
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
            _,line=pipe.line(rf"DRAINED NATIVE submitted={len(expected)} frames={frames} blocked={int(force)}",25);trace.append(line)
            _,line=pipe.line("DISCONNECTED NATIVE");trace.append(line)
            app.wait(timeout=5);require(app.returncode==0,"native player failed");pipe.finish()
            progress("post_disconnect",captured())
            require(not pactl("sink-inputs"),"native stream remains after disconnect")
            halt(recorder)
            data=(work/"capture.pcm").read_bytes()
            trace.append("capture_sha256="+hashlib.sha256(data).hexdigest())
            alignment(data,audible,trace)
        finally:
            cleanup=True
            if pipe:pipe.close()
            for proc in (app,recorder,server):
                try:halt(proc)
                except (OSError,sp.TimeoutExpired):cleanup=False
            if cleanup:(work/"unknown-lane-state").unlink()
            require(cleanup,"native lane cleanup unknown")


def run_pe(bits,mode,root,work,trace):
    wine=root/"install68";driver=(wine/"lib/wine/x86_64-unix/winepulse.so").resolve()
    net=work/"pulse.sock";server=recorder=app=pipe=None
    env=dict(os.environ,HOME=str(work),XDG_RUNTIME_DIR=str(work),XDG_CONFIG_HOME=str(work/"cfg"),
        PULSE_SERVER="unix:"+str(net),WINEPREFIX=str(work/"prefix"),WINEDLLOVERRIDES="mscoree,mshtml=",
        WINEDEBUG="-all",WINELOADER=str(wine/"bin/wine"),WINESERVER=str(wine/"bin/wineserver"))
    for k in ("GH_TOKEN","GITHUB_TOKEN","PULSE_SOURCE","PULSE_SINK","PULSE_COOKIE","PULSE_RUNTIME_PATH",
        "PULSE_CLIENTCONFIG","DBUS_SESSION_BUS_ADDRESS","LD_PRELOAD","CASKPORT_PA_TRACE"):
        env.pop(k,None)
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
            audible,guard,expected=payload(mode)
            headers,first,second,frames=layout(mode)
            (work/"audible.pcm").write_bytes(audible);(work/"guard.pcm").write_bytes(guard)
            for label,data in (("audible",audible),("guard",guard),("submitted",expected)):
                trace.append(f"{label}_frames={len(data)//4} {label}_sha256="+hashlib.sha256(data).hexdigest())
            recorder=sp.Popen(["parec","--raw","--device=gate.monitor","--format=s16le","--rate=48000","--channels=2","--latency-msec=30"],
                cwd=work,env=env,stdout=raw,stderr=log)
            wait_for(lambda:captured()>=48000,8,"no pre-roll");recorder_witness()
            require(not pactl("sink-inputs"),"playback before launch")
            cmd=[wine/"bin/wine",BASE/f"pe_force_headers{bits}.exe",mode]
            app=sp.Popen(cmd,cwd=work,env=env,stdin=sp.PIPE,stdout=sp.PIPE,stderr=log)
            pipe=Pipe(app)
            _,line=pipe.line(rf"READY PE{bits} mode={mode} headers={headers} first={first} second={second} total={frames}");trace.append(line)
            index=route();suspend(True);pipe.send("GO")
            _,line=pipe.line(rf"QUEUED headers={headers} first_pending=1 second_pending={int(headers==2)}");trace.append(line)
            deadline=time.monotonic()+3.5
            while time.monotonic()<deadline:
                require(states()[0].get("state")=="SUSPENDED" and app.poll() is None,"suspended PE route lost")
                time.sleep(.10)
            pipe.send("CHECK")
            pending_receipt=rf"samples=([0-9]+) pending={headers} callbacks=0"
            m,line=pipe.line("SUSPENDED_PE "+pending_receipt);trace.append(line)
            gate_ok=0<=int(m[1])<=frames
            trace.append("waveout_position_is_logical_not_pa_consumption=true")
            route(index)
            require(not active((work/"capture.pcm").read_bytes()),"nonzero capture before resume")
            m,line=pipe.line("PAUSED_PE "+pending_receipt);trace.append(line)
            pos=int(m[1]);gate_ok=gate_ok and 0<=pos<=frames
            route(index,corked=True);suspend(False);base=captured()
            progress("prewarm",base)
            sk,src=states()
            require(sk.get("state")!="SUSPENDED" and src.get("state")!="SUSPENDED","monitor still suspended")
            route(index,corked=True)
            require(not active((work/"capture.pcm").read_bytes()),"unexpected prewarm audio")
            pipe.send("RESUME")
            m,line=pipe.line("PAUSE_OBSERVED "+pending_receipt);trace.append(line)
            gate_ok=gate_ok and int(m[1])==pos
            _,line=pipe.line("RESTARTED_PE");trace.append(line)
            try:route(index,corked=False)
            except (ValueError,OSError,sp.CalledProcessError,sp.TimeoutExpired):
                trace.append("restart_route_unproven=true");gate_ok=False
            m,line=pipe.line(rf"DONE PE{bits} mode={mode} callbacks={headers} first_order=1 second_order={2 if headers==2 else 0} total={frames} position=([0-9]+)",25)
            trace.append(line);gate_ok=gate_ok and int(m[1])==frames
            app.wait(timeout=5);require(app.returncode==0,"PE player failed");pipe.finish()
            progress("post_close",captured())
            halt(recorder)
            data=(work/"capture.pcm").read_bytes();trace.append("capture_sha256="+hashlib.sha256(data).hexdigest())
            alignment(data,audible,trace)
            require(gate_ok,"PE early completion/pause position mismatch")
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
        prereq=not bits or outcomes.get("native-"+("single" if mode in ("single","event-single") else "single-tail"),False)
        if not prereq:
            trace.append("NOT_VERIFIED prerequisite_native_control_failed");passed=False;safe=True
        else:
            work=Path(tempfile.mkdtemp(dir=root,prefix="audio-fixture."))
            (work/"unknown-lane-state").touch(exist_ok=False)
            try:
                if bits and mode=="event-single":event_control(bits,"pause-prewarm",root,work,trace)
                elif bits:run_pe(bits,mode,root,work,trace)
                else:native_lane(mode,root,work,trace)
                trace.append("PASS");passed=True
            except Exception as exc:
                reason=str(exc) if type(exc) is ValueError else type(exc).__name__
                trace.append("NOT_VERIFIED reason="+reason[:160]);passed=False
            safe=finish_lane(work,root)
            if not safe:trace.append("cleanup=UNKNOWN private_work_retained");passed=False
        outcomes[name]=passed;ok=ok and passed
        (root/"results"/f"{name}-force-headers.log").write_text("\n".join(trace)+"\n")
        print("\n".join(trace),flush=True)
        if not safe:return 1
    return 0 if ok else 1

if __name__=="__main__":raise SystemExit(main())
