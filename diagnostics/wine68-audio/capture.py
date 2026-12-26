"""Cold/hold/prime equal-rate libpulse and WinMM controls; unchanged PCM oracle."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess as sp
import sys
import tempfile
import time

from oracle import RATE, N, measure, require, stimulus
from metadata import inspect_metadata, inspect_latencies

def halt(proc):
    if proc is not None and proc.poll() is None:
        proc.terminate()
        try: proc.wait(timeout=2)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)

def wait_for(predicate, timeout, what):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if predicate(): return
        time.sleep(.05)
    raise ValueError(what)

def finish_lane(work, root):
    """Discard only an exact owned private lane with no unresolved marker."""
    try:
        st=work.lstat()
        if (work.parent!=root or work.resolve()!=work or
                not re.fullmatch(r"audio-fixture\.[a-z0-9_]{8}",work.name) or
                not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid()):
            return False
        for name in ("unknown-lane-state","unknown-server-state"):
            marker=work/name
            if marker.exists() or marker.is_symlink():
                return False
        shutil.rmtree(work)
        return True
    except OSError:
        return False

def trials():
    """No duplicate guarded rows; those have already been measured."""
    return tuple((bits,mode,method)
                 for method in ("trivial","auto")
                 for bits,mode in ((0,"pacat-close"),(0,"pacat-prime"),
                                   (0,"fixed-close"),(0,"fixed-prime"),
                                   (0,"variable-close"),(0,"variable-prime"),
                                   (64,"close"),(64,"hold"),(64,"prime"),
                                   (32,"close"),(32,"hold"),(32,"prime")))

def input_payload(edge, signal):
    require(edge in ("close","hold","prime"),"unexpected edge mode")
    # Byte-identical to #65 input generation; never edit captured samples.
    return bytes(4*(RATE//5))+signal if edge=="prime" else signal

def native_receipt(out, rate_mode, edge, frames):
    p=re.fullmatch(rf"NATIVE_EDGE rate_mode={rate_mode} input={edge} frames={frames} drained=1 "
        r"prefill_frames=([0-9]{1,6}) uncork_ms=([0-9]{1,5}) last_write_ms=([0-9]{1,5}) "
        r"drain_wait_ms=([0-9]{1,5}) total_ms=([0-9]{1,5})",out)
    require(p is not None,"native drain unproven")
    prefill,uncork,last_write,drain_wait,total=map(int,p.groups())
    require(0<prefill<=frames and 0<=uncork<=last_write<=total<=30000 and
            total==last_write+drain_wait,"native drain timing invalid")
    return out

def require_comparison_metadata(row,label,bits,rate_mode,method):
    """Only compare actual equivalent PCM format and named variable routes."""
    require(row["same_rate_s16_stereo"]=="true","unexpected negotiated PCM format")
    if label in ("playback","recorder"):
        variable=label=="playback" and (bits or rate_mode=="variable")
        # Unknown is not copy. Variable routes require the actual method
        # measured in the previous run; another method is not equivalent.
        expected=("trivial",) if method=="trivial" else ("speex-float-1",)
        if not variable: expected=("unreported","copy")
        require(row["resample"] in expected,"unexpected actual resampler for comparison")


def capture(bits, mode, method, root, work, trace, rewind=None, terminal=False):
    base=Path(__file__).resolve().parent
    method_name=method
    rate_mode,edge=(None,mode) if bits else mode.split("-",1)
    sink_args=f"sink_name=gate format=s16le rate={RATE} channels=2"
    if rewind is not None:
        from rewind_capture import module_args,module_witness
        sink_args=module_args(rewind)
    wine=root/"install68"
    driver=(wine/"lib/wine/x86_64-unix/winepulse.so").resolve()
    net=work/"pulse.sock"
    server=recorder=app=None
    route_id=None
    interposer=(base/"libterminal_trace.so").resolve()
    env=dict(os.environ,HOME=str(work),XDG_RUNTIME_DIR=str(work),XDG_CONFIG_HOME=str(work/"cfg"),
             PULSE_SERVER="unix:"+str(net),WINEPREFIX=str(work/"prefix"),
             WINEDLLOVERRIDES="mscoree,mshtml=",WINEDEBUG="-all",
             WINELOADER=str(wine/"bin/wine"),WINESERVER=str(wine/"bin/wineserver"))
    for key in ("GH_TOKEN","GITHUB_TOKEN","PULSE_SOURCE","PULSE_SINK","PULSE_COOKIE",
                "PULSE_RUNTIME_PATH","PULSE_CLIENTCONFIG","DBUS_SESSION_BUS_ADDRESS"):
        env.pop(key,None)
    def pactl(kind):
        return json.loads(sp.check_output(["pactl","-f","json","list",kind],env=env,
                                          timeout=3,stderr=sp.DEVNULL))
    def meta(label,item,method=False):
        row=inspect_metadata(item,method)
        if label in ("playback","recorder"):
            row.update(inspect_latencies(item,"sink" if label=="playback" else "source"))
        trace.append(label+" "+" ".join(f"{k}={v}" for k,v in row.items()))
        if rewind is not None:
            require_comparison_metadata(row,label,bits,rate_mode,method_name)
    def stream_witness():
        nonlocal route_id
        active=[i for i in pactl("sink-inputs")
                if i["sink"]==sink and not i.get("corked",True) and not i.get("mute",True)]
        require(len(active)<=1,"unexpected concurrent playback")
        if not active: return False
        item=active[0]
        pid=str(item.get("properties",{}).get("application.process.id",""))
        if not re.fullmatch("[1-9][0-9]*",pid): return False
        if bits:
            try: maps=Path(f"/proc/{pid}/maps").read_text()
            except (FileNotFoundError,ProcessLookupError): return False
            if not any(row.endswith(" "+str(driver)) for row in maps.splitlines()): return False
        elif int(pid)!=app.pid: return False
        if terminal:
            try: maps=Path(f"/proc/{pid}/maps").read_text()
            except (FileNotFoundError,ProcessLookupError): return False
            if not any(row.endswith(" "+str(interposer)) for row in maps.splitlines()): return False
            index=item.get("index")
            require(type(index) is int and 0<=index<2**32-1,"invalid sink input index")
            route_id=(int(pid),index)
        meta("playback",item,True)
        return True
    with (work/"debug.log").open("wb") as logs, (work/"capture.pcm").open("wb") as raw:
        try:
            server=sp.Popen(["pulseaudio","--daemonize=no","--exit-idle-time=-1","--use-pid-file=no",
                "--log-target=stderr","-n",f"--resample-method={method}",
                "-L",f"module-native-protocol-unix socket={net}",
                "-L","module-null-sink "+sink_args],
                cwd=work,env=env,stdout=logs,stderr=logs)
            wait_for(net.is_socket,8,"private Pulse socket unavailable")
            wait_for(lambda:any(s["name"]=="gate" for s in pactl("sinks")),6,"null sink unavailable")
            sinks=pactl("sinks")
            sources=pactl("sources")
            require(len(sinks)==1 and sinks[0]["name"]=="gate","unexpected sinks")
            require(len(sources)==1 and sources[0]["name"]=="gate.monitor","unexpected sources")
            sink=sinks[0]["index"]
            if rewind is not None:
                trace.append(module_witness(pactl("modules"),rewind))
            meta("sink",sinks[0]);meta("monitor",sources[0])
            if bits:
                (work/"unknown-server-state").touch(exist_ok=False)
                reg=r"HKCU\Software\Wine\Drivers"
                sp.run([wine/"bin/wine","reg","add",reg,"/v","Audio","/d","pulse","/f"],cwd=work,env=env,
                       stdout=logs,stderr=logs,timeout=95,check=True)
                value=sp.check_output([wine/"bin/wine","reg","query",reg,"/v","Audio"],
                                      cwd=work,env=env,stderr=logs,timeout=20)
                require(re.search(rb"(?i)\bAudio\s+REG_SZ\s+pulse\s*$",value),"audio registry readback")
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
            if bits:
                cmd=[wine/"bin/wine",base/f"player{bits}.exe",edge]
            elif rate_mode=="pacat":
                # Original #65 native CLI: same latency, stream settings,
                # and finite file. Exit zero is not our explicit drain callback.
                cmd=["pacat","--playback","--raw","--device=gate","--format=s16le",
                     f"--rate={RATE}","--channels=2","--latency-msec=30","stimulus.pcm"]
            else:
                cmd=[base/"native",rate_mode,edge]
            trace.append(f"capture_at_launch_bytes={os.fstat(raw.fileno()).st_size}")
            began=time.monotonic_ns()
            app_env=env
            if terminal:
                require(interposer.is_file(),"diagnostic interposer unavailable")
                raw_trace=work/"terminal.pa"
                raw_trace.touch(mode=0o600,exist_ok=False)
                health=work/"terminal.pa.healthy"
                with os.fdopen(os.open(health,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as marker:
                    marker.write(b"healthy\n")
                app_env=dict(env,LD_PRELOAD=str(interposer),CASKPORT_PA_TRACE=str(raw_trace),
                             CASKPORT_PA_TRACE_HEALTH=str(health))
                if bits: app_env["WINEDEBUG"]="-all,+timestamp,+pid,+tid,+pulse,+winmm,+mmdevapi"
            app=sp.Popen(cmd,cwd=work,env=app_env,stdout=sp.PIPE,stderr=logs,text=True)
            witnessed=False
            end=time.monotonic()+25
            while app.poll() is None and time.monotonic()<end:
                if not witnessed and stream_witness():
                    trace.append("route=sealed-winepulse" if bits else
                                 "route=native-pacat" if rate_mode=="pacat" else "route=native-libpulse")
                    trace.append(f"capture_at_witness_bytes={os.fstat(raw.fileno()).st_size} "+
                                 f"route_witness_ms={(time.monotonic_ns()-began)//1_000_000}")
                    witnessed=True
                time.sleep(.075)
            out=app.communicate(timeout=2)[0].strip()
            require(app.returncode==0,"player failed")
            if bits:
                played=re.fullmatch(rf"PLAYED PE{bits} frames={frames} ms=(\d+) mode={edge}",out)
                require(played and 2500<=int(played[1])-(frames-N)//48<=5000,"play clock mismatch")
                trace.append(out)
                trace.append("wine_done=WHDR_DONE_AND_WAVEOUT_CLOSE_SUCCESS")
            elif rate_mode=="pacat":
                require(not out,"unexpected native pacat stdout")
                trace.append("native_pacat=exit0 explicit_drain_callback=unobserved")
            else:
                trace.append(native_receipt(out,rate_mode,edge,frames))
            require(witnessed,"playback route unproven")
            written=os.fstat(raw.fileno()).st_size
            trace.append(f"capture_at_player_exit_bytes={written} player_total_ms={(time.monotonic_ns()-began)//1_000_000}")
            wait_for(lambda:os.fstat(raw.fileno()).st_size>=written+2*RATE,5,"no post-roll")
            require(server.poll() is None and recorder.poll() is None,"capture path exited")
            halt(recorder)
            data=(work/"capture.pcm").read_bytes()
            trace.append(f"capture_final_bytes={len(data)} post_exit_bytes={len(data)-written}")
            trace.append("capture_sha256="+hashlib.sha256(data).hexdigest())
            trace_ok=True
            if terminal:
                from terminal_trace import terminal_summary
                try:
                    require(route_id is not None,"interposer route unproven")
                    summary,trace_ok=terminal_summary(raw_trace,work/"debug.log",*route_id,bits,frames)
                    trace.extend(summary)
                except (ValueError,OSError,UnicodeError) as exc:
                    trace_ok=False
                    safe_reason=str(exc) if type(exc) is ValueError else type(exc).__name__
                    trace.append("terminal_trace_unknown="+safe_reason[:160])
            trace.append("phase=strict-oracle")
            trace.append(measure(data,trace))
            require(trace_ok,"terminal trace unproven")

        finally:
            cleanup_ok=True
            # Terminate only our exact Popen handles even if earlier cleanup failed.
            for proc in (app,recorder):
                try: halt(proc)
                except (OSError,sp.TimeoutExpired):
                    cleanup_ok=False
            marker=work/"unknown-server-state"
            if marker.exists() or marker.is_symlink():
                try:
                    # The independent lock/identity + process witness owns prefix
                    # cleanup. Its raw command logs and PID details stay private.
                    q=sp.run([sys.executable,"-B",str(base/"quiesce.py"),str(wine),str(work),
                              str(work/"prefix"),str(work/"prefix-quiescence.log")],
                             cwd=work,env=env,stdout=logs,stderr=logs,timeout=95)
                    proved=q.returncode==0 and not marker.exists() and not marker.is_symlink()
                except (OSError,sp.TimeoutExpired):
                    proved=False
                trace.append("prefix_cleanup="+("QUIESCED" if proved else "UNKNOWN"))
                cleanup_ok=cleanup_ok and proved
            try: halt(server)
            except (OSError,sp.TimeoutExpired): cleanup_ok=False
            if cleanup_ok:
                (work/"unknown-lane-state").unlink()
            require(cleanup_ok,"private lane cleanup unproven; stop and retain")

def main(trial_set=None,rewind=None,terminal=False):
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and
            os.environ.get("GITHUB_REPOSITORY")=="CaskPort/wine","runner scope")
    root=Path(os.environ["RUNNER_TEMP"])
    require(root.resolve()==root and root.is_dir(),"unsafe runner temp")
    ok=True
    for bits,mode,method in (trials() if trial_set is None else trial_set):
        lane=(f"PE{bits}_WAVEOUT_{mode.upper()}" if bits else "PULSE_"+mode.upper().replace("-","_"))+"_"+method.upper()
        trace=["lane="+lane,"configured_resample_method="+method]
        if rewind is not None: trace.append("configured_rewind="+rewind)
        if terminal: trace.append("terminal_interposer=enabled")
        work=Path(tempfile.mkdtemp(dir=root,prefix="audio-fixture."))
        (work/"unknown-lane-state").touch(exist_ok=False)
        try:
            if terminal: capture(bits,mode,method,root,work,trace,rewind=rewind,terminal=True)
            elif rewind is None: capture(bits,mode,method,root,work,trace)
            else: capture(bits,mode,method,root,work,trace,rewind=rewind)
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
        (root/"results"/f"pe{bits}-{mode}-{method}-audio.log").write_text(result)
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as summary: print(verdict,file=summary)
        if not safe:
            return 1
    return 0 if ok else 1

if __name__=="__main__":
    raise SystemExit(main())
