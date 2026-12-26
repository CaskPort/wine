"""Native-only cold PCM discriminator: default null-sink rewinds vs disabled."""
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import tempfile
import time

from capture import finish_lane,halt,input_payload,native_receipt,wait_for
from metadata import inspect_latencies,inspect_metadata
from oracle import RATE,N,measure,require,stimulus

TRIALS=(("pacat","close","default"),("pacat","close","disabled"),
        ("fixed","close","default"),("fixed","close","disabled"),
        ("fixed","prime","disabled"))

def module_args(mode):
    require(mode in ("default","disabled"),"invalid null-sink mode")
    original=f"sink_name=gate format=s16le rate={RATE} channels=2"
    return original+(" norewinds=true" if mode=="disabled" else "")

def module_witness(modules,mode):
    sinks=[m for m in modules if m.get("name")=="module-null-sink"]
    require(len(sinks)==1 and sinks[0].get("argument")==module_args(mode),
            "actual module-null-sink argument not proven")
    return "sink_module=module-null-sink argument="+module_args(mode).replace(" ",";")

def capture_native(client,edge,mode,root,work,trace):
    base=Path(__file__).resolve().parent
    net=work/"pulse.sock"
    server=recorder=app=None
    env=dict(os.environ,HOME=str(work),XDG_RUNTIME_DIR=str(work),XDG_CONFIG_HOME=str(work/"cfg"),
             PULSE_SERVER="unix:"+str(net))
    for key in ("GH_TOKEN","GITHUB_TOKEN","PULSE_SOURCE","PULSE_SINK","PULSE_COOKIE",
                "PULSE_RUNTIME_PATH","PULSE_CLIENTCONFIG","DBUS_SESSION_BUS_ADDRESS",
                "WINEPREFIX","WINELOADER","WINESERVER"):
        env.pop(key,None)
    # Explicit isolated local socket on every client; no external backend.
    def pactl(kind):
        return json.loads(sp.check_output(["pactl","-f","json","list",kind],env=env,
                                          timeout=3,stderr=sp.DEVNULL))
    def meta(label,item,method=False):
        row=inspect_metadata(item,method)
        if label in ("playback","recorder"):
            row.update(inspect_latencies(item,"sink" if label=="playback" else "source"))
        trace.append(label+" "+" ".join(f"{k}={v}" for k,v in row.items()))
        require(row["same_rate_s16_stereo"]=="true","unexpected negotiated PCM format")
        if method:
            # Unknown is recorded as such; it is NOT inferred to be copy.
            require(row["resample"] in ("unreported","copy"),"unexpected named fixed-rate resampler")
    def stream_witness():
        active=[i for i in pactl("sink-inputs")
                if i["sink"]==sink and not i.get("corked",True) and not i.get("mute",True)]
        require(len(active)<=1,"unexpected concurrent playback")
        if not active: return False
        item=active[0]
        if str(item.get("properties",{}).get("application.process.id"))!=str(app.pid):
            return False
        meta("playback",item,True)
        return True
    with (work/"debug.log").open("wb") as logs,(work/"capture.pcm").open("wb") as raw:
        try:
            # Same prior Pulse daemon arguments and log level, except explicit
            # module option norewinds=true in the disabled arm.
            server=sp.Popen(["pulseaudio","--daemonize=no","--exit-idle-time=-1","--use-pid-file=no",
                "--log-target=stderr","-n","--resample-method=trivial",
                "-L",f"module-native-protocol-unix socket={net}",
                "-L","module-null-sink "+module_args(mode)],
                cwd=work,env=env,stdout=logs,stderr=logs)
            wait_for(net.is_socket,8,"private Pulse socket unavailable")
            wait_for(lambda:any(s["name"]=="gate" for s in pactl("sinks")),6,"null sink unavailable")
            sinks=pactl("sinks");sources=pactl("sources")
            require(len(sinks)==1 and sinks[0]["name"]=="gate","unexpected sinks")
            require(len(sources)==1 and sources[0]["name"]=="gate.monitor","unexpected sources")
            sink=sinks[0]["index"]
            trace.append(module_witness(pactl("modules"),mode))
            meta("sink",sinks[0]);meta("monitor",sources[0])
            signal=stimulus().tobytes()
            payload=input_payload(edge,signal)
            frames=len(payload)//4
            trace.append("payload_sha256="+hashlib.sha256(signal).hexdigest())
            trace.append("input_sha256="+hashlib.sha256(payload).hexdigest())
            trace.append(f"payload_frames={N} submitted_frames={frames}")
            (work/"stimulus.pcm").write_bytes(payload)
            recorder=sp.Popen(["parec","--raw","--device=gate.monitor","--format=s16le",
                              f"--rate={RATE}","--channels=2","--latency-msec=30"],
                              cwd=work,env=env,stdout=raw,stderr=logs)
            wait_for(lambda:os.fstat(raw.fileno()).st_size>=RATE,8,"no pre-roll")
            require(not any(not i.get("corked",True) for i in pactl("sink-inputs")),"nonempty baseline")
            output=pactl("source-outputs")
            require(len(output)==1 and output[0].get("source")==sources[0]["index"] and
                    str(output[0].get("properties",{}).get("application.process.id"))==str(recorder.pid),
                    "monitor recorder route unproven")
            meta("recorder",output[0],True)
            if client=="pacat":
                cmd=["pacat","--playback","--raw","--device=gate","--format=s16le",
                     f"--rate={RATE}","--channels=2","--latency-msec=30","stimulus.pcm"]
            else:
                cmd=[base/"native","fixed",edge]
            trace.append(f"capture_at_launch_bytes={os.fstat(raw.fileno()).st_size}")
            began=time.monotonic_ns()
            app=sp.Popen(cmd,cwd=work,env=env,stdout=sp.PIPE,stderr=logs,text=True)
            witnessed=False
            end=time.monotonic()+25
            while app.poll() is None and time.monotonic()<end:
                if not witnessed and stream_witness():
                    trace.append("route=native-pacat" if client=="pacat" else "route=native-libpulse")
                    trace.append(f"capture_at_witness_bytes={os.fstat(raw.fileno()).st_size} "+
                                 f"route_witness_ms={(time.monotonic_ns()-began)//1_000_000}")
                    witnessed=True
                time.sleep(.075)
            out=app.communicate(timeout=2)[0].strip()
            require(app.returncode==0,"native player failed")
            if client=="pacat":
                require(not out,"unexpected native pacat stdout")
                trace.append("native_pacat=exit0 explicit_drain_callback=unobserved")
            else:
                trace.append(native_receipt(out,"fixed",edge,frames))
            require(witnessed,"playback route unproven")
            written=os.fstat(raw.fileno()).st_size
            trace.append(f"capture_at_player_exit_bytes={written} player_total_ms={(time.monotonic_ns()-began)//1_000_000}")
            wait_for(lambda:os.fstat(raw.fileno()).st_size>=written+2*RATE,5,"no post-roll")
            require(server.poll() is None and recorder.poll() is None,"capture path exited")
            halt(recorder)
            data=(work/"capture.pcm").read_bytes()
            trace.append(f"capture_final_bytes={len(data)} post_exit_bytes={len(data)-written}")
            trace.append("capture_sha256="+hashlib.sha256(data).hexdigest())
            trace.append("phase=strict-oracle")
            trace.append(measure(data,trace))
        finally:
            clean=True
            for proc in (app,recorder,server):
                try:
                    halt(proc)
                    if proc is not None and proc.poll() is None: clean=False
                except (OSError,sp.TimeoutExpired):
                    clean=False
            if clean:
                (work/"unknown-lane-state").unlink()
            require(clean,"native lane cleanup unproven; stop and retain")

def main():
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and
            os.environ.get("GITHUB_REPOSITORY")=="CaskPort/wine","runner scope")
    root=Path(os.environ["RUNNER_TEMP"])
    require(root.resolve()==root and root.is_dir(),"unsafe runner temp")
    ok=True
    for client,edge,mode in TRIALS:
        lane=f"NATIVE_{client.upper()}_{edge.upper()}_{mode.upper()}"
        trace=["lane="+lane,"configured_method=trivial","configured_rewind="+mode]
        work=Path(tempfile.mkdtemp(dir=root,prefix="audio-fixture."))
        (work/"unknown-lane-state").touch(exist_ok=False)
        try:
            capture_native(client,edge,mode,root,work,trace)
            verdict=lane+"_STEREO_MATCH"
        except Exception as exc:
            ok=False
            reason=str(exc) if type(exc) is ValueError else type(exc).__name__
            if isinstance(exc,sp.CalledProcessError): trace.append(f"child_exit={exc.returncode}")
            if isinstance(exc,sp.TimeoutExpired): trace.append(f"timeout_seconds={exc.timeout}")
            trace.append("reason="+reason[:240].replace("\n"," "))
            verdict=lane+"_NOT_VERIFIED"
        safe=finish_lane(work,root)
        if not safe:
            ok=False
            verdict=lane+"_NOT_VERIFIED"
            trace.append("cleanup=UNKNOWN private_work_retained; remaining lanes not run")
        result="\n".join(trace+[verdict])+"\n"
        print(result,flush=True)
        (root/"results"/f"{client}-{edge}-{mode}-rewind.log").write_text(result)
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as summary: print(verdict,file=summary)
        if not safe: return 1
    return 0 if ok else 1

if __name__=="__main__":
    raise SystemExit(main())
