"""Run only on the isolated hosted test job. Seat and client evidence are independent."""
import os
import re
import subprocess as sp
import sys
import tempfile
import time
from pathlib import Path

from verify_touch import verify

def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def read(p):
    if not p.exists():
        return ""
    require(p.stat().st_size < 20_000_000, "trace bound")
    return p.read_text(errors="replace")

def wait_for(fn, deadline=5):
    end = time.monotonic() + deadline
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.05)
    return False

def trace(data):
    return re.findall(r"wl_touch[@#](\d+)\.(down|motion|up|cancel|frame)\(([^)\n]*)\)", data)

def protocol(lines, contact, surface):
    fields = [(o, kind, [p.strip() for p in args.split(",")]) for o, kind, args in lines]
    require([e[1] for e in fields] == ["down","frame","motion","frame","up","frame"], "protocol order")
    require(len(set(e[0] for e in fields)) == 1, "contact object changed")
    down, move, up = [fields[i][2] for i in (0,2,4)]
    require(len(down)==6 and len(move)==4 and len(up)==3, "protocol field count")
    require(re.fullmatch(r"wl_surface[@#]"+str(surface), down[2]), "surface changed")
    require(down[3] == move[1] == up[2] == str(contact), "contact mismatch")
    require([float(v) for v in down[-2:]+move[-2:]] == [100,100,320,240], "motion geometry")

def stop(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(3)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait()

def run(bits, contact, work, evidence, wine, weston):
    label = f"PE{bits} id={contact}"
    obs, wire, seat = work/"app", work/"wire", work/"seat"
    fifo = work/"fifo"
    os.mkfifo(fifo,0o600)
    socket = work/"wl-test"
    local = dict(os.environ, XDG_RUNTIME_DIR=str(work), WAYLAND_DISPLAY=socket.name,
                 WINEPREFIX=str(work/"prefix"), WINEDLLOVERRIDES="mscoree,mshtml=",
                 WINELOADER=str(wine/"bin/wine"), WINESERVER=str(wine/"bin/wineserver"),
                 WINEDEBUG="-all")
    west = dict(local, TOUCH59_FIFO=str(fifo), TOUCH59_ID=str(contact),
                LD_LIBRARY_PATH=str(weston/"lib/x86_64-linux-gnu"))
    app = compositor = None
    notes = []
    rc = -1
    try:
        with (work/"startup").open("w") as boot:
            compositor = sp.Popen([weston/"bin/weston", "--backend=headless-backend.so",
                "--shell=kiosk-shell.so","--socket="+socket.name,"--idle-time=0",
                "--width=640","--height=480","--no-config","--modules=touch-seat.so",
                "--log="+str(seat)], env=west, stdout=boot, stderr=boot)
            require(wait_for(lambda: socket.is_socket() and f"TOUCH59 READY id={contact}" in read(seat),12),
                    "Weston/seat unavailable")
            notes.append("phase=seat")
            details=sp.check_output(["wayland-info"], env=local, stderr=boot, timeout=5, text=True)
            require(re.search(r"capabilities:[^\n]*\btouch\b",details), "no advertised touch")
            notes.append("phase=touch_capability")
            sp.run([wine/"bin/wine","reg","add",r"HKCU\Software\Wine\Drivers","/v","Graphics",
                    "/d","wayland","/f"],env=local,stdout=boot,stderr=boot,timeout=85,check=True)
            notes.append("phase=prefix")
            with obs.open("w") as out,wire.open("w") as err:
                app=sp.Popen([wine/"bin/wine",Path.cwd()/f"observer{bits}.exe"],
                    env=dict(local,WAYLAND_DEBUG="client",WINEDEBUG="-all,+loaddll"),
                    stdout=out,stderr=err)
            ready=f"READY {bits} "
            require(wait_for(lambda: read(obs).startswith(ready) or app.poll() is not None,35)
                    and read(obs).startswith(ready), "observer did not emit READY")
            require(app.poll() is None,"observer exited after READY")
            require(re.search(r"Loaded .*winewayland\.drv\b",read(wire),re.I) and
                    not re.search(r"Loaded .*winex11\.drv\b",read(wire),re.I), "unproven backend")
            require(re.search(r"get_touch\(new id wl_touch[@#]",read(wire)), "no wl_touch binding")
            notes.append("backend=winewayland DISPLAY=unset")
            fd=os.open(fifo,os.O_WRONLY | os.O_NONBLOCK)
            with os.fdopen(fd,"wb",buffering=0) as ctl:
                def pick():
                    ctl.write(b"?")
                    return re.search(r"TOUCH59 TARGET surface=(\d+)",read(seat))
                require(wait_for(pick,3), "640x480 target not mapped")
                sid=int(re.search(r"TOUCH59 TARGET surface=(\d+)",read(seat))[1])
                require(not trace(read(wire)) and len(read(obs).splitlines())==1,"events before down")
                for step,cmd in enumerate("DMU",1):
                    before=len(read(obs).splitlines())
                    ctl.write(cmd.encode())
                    ack=f"TOUCH59 ACK {cmd} id={contact} surface={sid}"
                    require(wait_for(lambda: ack in read(seat),1), "seat did not acknowledge "+cmd)
                    require(wait_for(lambda: len(trace(read(wire)))>=step*2,2), "protocol missing "+cmd)
                    notes.append("protocol_"+cmd+"=ack")
                    expected={"D":"DOWN","M":"MOVE","U":"UP"}[cmd]
                    def observed():
                        matches=[s.split() for s in read(obs).splitlines()[before:] if len(s.split())>=6]
                        return all(any(r[0]==lane and r[2]==expected and
                            (cmd!="M" or int(r[4])>=(20000 if lane=="TOUCH" else 200))
                            for r in matches) for lane in ("POINTER","TOUCH"))
                    notes.append("app_"+cmd+"="+("ack" if wait_for(observed,1) else "absent"))
            rc=app.wait(timeout=6)
            require(compositor.poll() is None,"compositor exited")
            protocol(trace(read(wire)),contact,sid)
            require(rc==0 and not any(x.endswith("absent") for x in notes), "app delivery incomplete")
            verify(read(obs),bits)
            notes.append("observation=matched")
    finally:
        stop(app)
        if Path(local["WINEPREFIX"]).exists():
            try:
                sp.run([wine/"bin/wineserver","-k"],env=local,timeout=6,
                       stdout=sp.DEVNULL,stderr=sp.DEVNULL)
            except sp.TimeoutExpired:
                pass
        stop(compositor)
        # Retain only the bounded numeric witness, not unrestricted logs, paths or environment.
        logs=[label+f" exit={rc}"]+notes
        if app is not None:
            logs.append("observer_exit="+str(app.poll()))
        if compositor is not None:
            logs.append("compositor_exit="+str(compositor.poll()))
        logs.extend(s for s in read(obs).splitlines()[:64] if
                    re.fullmatch(r"(?:READY|TOUCH|POINTER|END|ERROR) [A-Za-z0-9 _-]{1,128}",s))
        for obj,kind,args in trace(read(wire))[:16]:
            if re.fullmatch(r"[0-9,. @#wl_surface-]{0,128}",args):
                logs.append(f"wl_touch@{obj}.{kind}({args})")
        logs.extend(re.findall(r"TOUCH59 ACK [DMU] id=\d+ surface=\d+",read(seat))[:4])
        (evidence/f"pe{bits}-contact{contact}.log").write_text("\n".join(logs)+"\n")
        for line in logs:
            print("TOUCH59_WITNESS "+line, flush=True)

def main():
    env=os.environ
    require(env.get("RUNNER_ENVIRONMENT")=="github-hosted" and env.get("GITHUB_ACTIONS")=="true"
            and env.get("GITHUB_REPOSITORY")=="CaskPort/wine","host")
    for key in ("DISPLAY","XAUTHORITY","WAYLAND_SOCKET","WINEDLLPATH","WINEARCH","GH_TOKEN","GITHUB_TOKEN"):
        env.pop(key,None)
    rt=Path(env["RUNNER_TEMP"])
    evidence=rt/"archive59-evidence"
    require((evidence/"seal.log").read_text().strip()==
            "ARCHIVE59_SEALED source=4771695dfa3da01e96b8154c60504eaf1a2b5c06 "
            "inner_sha256=11ebef2ae89fc4072a797535a10338bfea994ceeb7ee4269824b8f62cfb281d8 "
            "boot=PE32_AND_PE64","seal")
    result=0
    for bits in (64,32):
        for contact in (7,0,1):
            with tempfile.TemporaryDirectory(dir=rt,prefix="t59-") as tmp:
                try:
                    run(bits,contact,Path(tmp),evidence,rt/"archive59-install",rt/"weston-iso")
                    print(f"Wine59 PE{bits} contact={contact} native trace and client matched",flush=True)
                except (ValueError, OSError, sp.SubprocessError) as e:
                    print(f"Wine59 PE{bits} contact={contact} NOT VERIFIED: "
                          + (str(e) if isinstance(e,ValueError) else type(e).__name__),flush=True)
                    result=1
                    if contact==7:
                        break
    sys.exit(result)

if __name__=="__main__":
    main()
