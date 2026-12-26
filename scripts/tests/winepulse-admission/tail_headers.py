"""One versus two WinMM headers, same sealed binary; no terminal fix."""
import hashlib,json,os,re,subprocess as sp,sys,tempfile
from pathlib import Path
from capture import finish_lane,halt,wait_for
from metadata import inspect_metadata,inspect_latencies
from oracle import N,RATE,measure,require,stimulus
from rewind_capture import module_args,module_witness
from runtime_gate import Pipe
BASE=Path(__file__).resolve().parent
PAD=RATE//5
NATIVE=("single","single-tail")
PE=tuple((b,m) for b in (32,64) for m in ("single","single-tail","two-tail"))

def layout(mode):
    require(mode in ("single","single-tail","two-tail"),"invalid header mode")
    total=N+(PAD if mode!="single" else 0)
    return (2 if mode=="two-tail" else 1,N+PAD if mode=="single-tail" else N,
            PAD if mode=="two-tail" else 0,total)

def payload(mode):
    raw=stimulus().tobytes()
    require(hashlib.sha256(raw).hexdigest()=="8e7bdb4a6187e443f5967b8d3101081ee555d9c23b79c14bf2285b06de63ed6a",
            "original chirp hash mismatch")
    guard=bytes(PAD*4)
    return raw,guard,raw+(guard if mode!="single" else b"")

def exact_pcm(data,trace):
    metrics=measure(data,trace)  # unchanged historical strict oracle
    m=re.fullmatch(r"offset=([0-9]+) frames=144000 .*",metrics)
    require(m is not None,"oracle alignment receipt missing")
    start=int(m[1])*4;end=start+N*4
    exact=data[start:end]==stimulus().tobytes()
    no_spill=not any(data[:start]) and not any(data[end:])
    trace.append(f"literal_audible_match={str(exact).lower()} literal_zero_outside={str(no_spill).lower()}")
    require(exact and no_spill,"literal same-rate audible or spill mismatch")
    return metrics

def run_lane(bits,mode,root,work,trace):
    wine=root/"install68";driver=(wine/"lib/wine/x86_64-unix/winepulse.so").resolve()
    net=work/"pulse.sock";server=recorder=app=pipe=None
    env=dict(os.environ,HOME=str(work),XDG_RUNTIME_DIR=str(work),XDG_CONFIG_HOME=str(work/"cfg"),
        PULSE_SERVER="unix:"+str(net),WINEPREFIX=str(work/"prefix"),WINEDLLOVERRIDES="mscoree,mshtml=",
        WINEDEBUG="-all",WINELOADER=str(wine/"bin/wine"),WINESERVER=str(wine/"bin/wineserver"))
    for k in ("GH_TOKEN","GITHUB_TOKEN","PULSE_SOURCE","PULSE_SINK","PULSE_COOKIE","PULSE_RUNTIME_PATH",
        "PULSE_CLIENTCONFIG","DBUS_SESSION_BUS_ADDRESS","LD_PRELOAD","CASKPORT_PA_TRACE"):env.pop(k,None)
    def pactl(kind):
        return json.loads(sp.check_output(["pactl","-f","json","list",kind],env=env,timeout=3,stderr=sp.DEVNULL))
    def route(index=None,active=False):
        items=[]
        def locate():
            nonlocal items
            items=[i for i in pactl("sink-inputs") if i.get("sink")==sink]
            return len(items)==1 and (not active or not items[0].get("corked",True))
        wait_for(locate,5,"single playback route unproven")
        item=items[0];pid=str(item.get("properties",{}).get("application.process.id",""))
        require(re.fullmatch("[1-9][0-9]*",pid),"invalid playback identity")
        if bits:
            maps=Path(f"/proc/{pid}/maps").read_text()
            require(any(l.endswith(" "+str(driver)) for l in maps.splitlines()),"sealed winepulse route unproven")
        else:require(int(pid)==app.pid,"native PID mismatch")
        if index is not None:require((pid,item.get("index"))==index,"playback route changed")
        require(not item.get("mute",True),"playback muted")
        meta=inspect_metadata(item,True);meta.update(inspect_latencies(item,"sink"))
        require(meta["same_rate_s16_stereo"]=="true" and meta["resample"]=="trivial","playback format/method mismatch")
        trace.append(("active_playback " if active else "ready_playback ")+" ".join(f"{k}={v}" for k,v in meta.items()))
        trace.append("route="+("sealed-winepulse" if bits else "native-libpulse"))
        return pid,item["index"]
    with (work/"debug.log").open("wb") as log,(work/"capture.pcm").open("wb") as raw:
        try:
            server=sp.Popen(["pulseaudio","--daemonize=no","--exit-idle-time=-1","--use-pid-file=no","--log-target=stderr",
                "-n","--resample-method=trivial","-L",f"module-native-protocol-unix socket={net}",
                "-L","module-null-sink "+module_args("disabled")],cwd=work,env=env,stdout=log,stderr=log)
            wait_for(net.is_socket,8,"private PA socket unavailable")
            wait_for(lambda:any(i["name"]=="gate" for i in pactl("sinks")),6,"private sink unavailable")
            sk=pactl("sinks");src=pactl("sources")
            require(len(sk)==len(src)==1 and sk[0]["name"]=="gate" and src[0]["name"]=="gate.monitor","unexpected routes")
            sink=sk[0]["index"];source=src[0]["index"]
            trace.append(module_witness(pactl("modules"),"disabled"))
            for label,item in (("sink",sk[0]),("monitor",src[0])):
                meta=inspect_metadata(item);trace.append(label+" "+" ".join(f"{k}={v}" for k,v in meta.items()))
                require(meta["same_rate_s16_stereo"]=="true","virtual route format mismatch")
            if bits:
                (work/"unknown-server-state").touch(exist_ok=False);reg=r"HKCU\Software\Wine\Drivers"
                sp.run([wine/"bin/wine","reg","add",reg,"/v","Audio","/d","pulse","/f"],cwd=work,env=env,stdout=log,stderr=log,timeout=95,check=True)
                v=sp.check_output([wine/"bin/wine","reg","query",reg,"/v","Audio"],cwd=work,env=env,stderr=log,timeout=20)
                require(re.search(rb"(?i)\bAudio\s+REG_SZ\s+pulse\s*$",v),"audio registry readback")
            audible,guard,total=payload(mode)
            (work/"audible.pcm").write_bytes(audible);(work/"guard.pcm").write_bytes(guard)
            (work/"stimulus.pcm").write_bytes(total)
            for label,data in (("audible",audible),("guard",guard),("submitted",total)):
                trace.append(f"{label}_frames={len(data)//4} {label}_sha256="+hashlib.sha256(data).hexdigest())
            headers,first,second,frames=layout(mode)
            recorder=sp.Popen(["parec","--raw","--device=gate.monitor","--format=s16le","--rate=48000","--channels=2","--latency-msec=30"],
                cwd=work,env=env,stdout=raw,stderr=log)
            wait_for(lambda:os.fstat(raw.fileno()).st_size>=48000,8,"no pre-roll")
            outs=pactl("source-outputs")
            require(len(outs)==1 and outs[0].get("source")==source and
                    str(outs[0].get("properties",{}).get("application.process.id"))==str(recorder.pid),"monitor recorder unproven")
            meta=inspect_metadata(outs[0],True);trace.append("recorder "+" ".join(f"{k}={v}" for k,v in meta.items()))
            require(meta["same_rate_s16_stereo"]=="true" and meta["resample"] in ("unreported","copy"),"recorder format/method mismatch")
            require(not pactl("sink-inputs"),"playback before launch")
            cmd=[wine/"bin/wine",BASE/f"pe_tail_headers{bits}.exe",mode] if bits else [BASE/"native_resume_gate","reference"]
            app=sp.Popen(cmd,cwd=work,env=env,stdin=sp.PIPE,stdout=sp.PIPE,stderr=log)
            pipe=Pipe(app)
            ready=(rf"READY PE{bits} mode={mode} headers={headers} first={first} second={second} total={frames}" if bits
                   else rf"READY NATIVE rate=48000 frames={frames}")
            _,line=pipe.line(ready);trace.append(line);identity=route();pipe.send("GO")
            if bits:
                _,line=pipe.line(rf"QUEUED headers={headers} first_pending=1 second_pending={int(headers==2)}")
                trace.append(line)
            active_ok=True
            try:route(identity,active=True)
            except (ValueError,OSError,sp.CalledProcessError,sp.TimeoutExpired):
                trace.append("active_route_unproven=true");active_ok=False
            if bits:
                m,line=pipe.line(rf"DONE PE{bits} mode={mode} callbacks={headers} first_order=1 second_order={2 if headers==2 else 0} total={frames} elapsed_ms=([0-9]+)",20)
                trace.append(line)
                elapsed=int(m[1]);timing_ok=2500<=elapsed-(frames-N)//48<=5000
                trace.append("completed_header_count_and_order_proven=true")
            else:
                _,line=pipe.line(rf"DRAINED NATIVE submitted={frames*4} frames={frames} blocked=0",25);trace.append(line)
                _,line=pipe.line("DISCONNECTED NATIVE");trace.append(line);timing_ok=True
            app.wait(timeout=5);require(app.returncode==0,"player exit failure");pipe.finish()
            written=os.fstat(raw.fileno()).st_size
            wait_for(lambda:os.fstat(raw.fileno()).st_size>=written+96000,5,"no post-roll")
            require(server.poll() is None and recorder.poll() is None,"capture path exited")
            halt(recorder);data=(work/"capture.pcm").read_bytes()
            trace.append("capture_sha256="+hashlib.sha256(data).hexdigest())
            trace.append("phase=strict-oracle")
            trace.append(exact_pcm(data,trace))
            require(active_ok and timing_ok,"active-route or elapsed witness unproven")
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
            require(clean,"lane cleanup unknown")

def main():
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and os.environ.get("GITHUB_REPOSITORY")=="CaskPort/wine","runner scope")
    root=Path(os.environ["RUNNER_TEMP"]);require(root.resolve()==root and root.is_dir(),"unsafe runner temp")
    outcomes={};ok=True
    for bits,mode in [(0,m) for m in NATIVE]+list(PE):
        name=("native-" if not bits else f"pe{bits}-")+mode
        trace=["lane="+name]
        prerequisite=not bits or outcomes.get("native-"+("single" if mode=="single" else "single-tail"),False)
        if not prerequisite:
            trace.append("NOT_VERIFIED prerequisite_matching_native_control_failed");passed=False;safe=True
        else:
            work=Path(tempfile.mkdtemp(dir=root,prefix="audio-fixture."));(work/"unknown-lane-state").touch(exist_ok=False)
            try:run_lane(bits,mode,root,work,trace);trace.append("PASS");passed=True
            except Exception as exc:
                reason=str(exc) if type(exc) is ValueError else type(exc).__name__
                trace.append("NOT_VERIFIED reason="+reason[:160]);passed=False
            safe=finish_lane(work,root)
            if not safe:trace.append("cleanup=UNKNOWN private_work_retained");passed=False
        outcomes[name]=passed;ok=ok and passed
        (root/"results"/f"{name}-tail-headers.log").write_text("\n".join(trace)+"\n")
        print("\n".join(trace),flush=True)
        if not safe:return 1
    return 0 if ok else 1
if __name__=="__main__":raise SystemExit(main())
