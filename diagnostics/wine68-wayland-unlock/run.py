import json
import os
from pathlib import Path
import subprocess as sp
import sys
import shutil
from time import monotonic, sleep
from seat import Pointer
from oracle import control, observed

LIMIT=32*1024*1024

def ipc(kind):
    return json.loads(sp.check_output(["swaymsg","-r","-t","get_"+kind],timeout=4))

def views(node):
    if node.get("name")=="CaskMouseObserver" and node.get("visible") and node.get("shell")=="xdg_shell":
        yield node
    for x in node.get("nodes",[])+node.get("floating_nodes",[]):
        yield from views(x)

def launch(work, logs, name, executable, args, prefix, watch=False):
    env=dict(os.environ,WINEPREFIX=str(prefix), WINEDEBUG="+seh,+msg", WAYLAND_DEBUG="client" if watch else "")
    out=logs/(name+".stdout")
    err=logs/(name+".stderr")
    record={"case":name,"mapped":False,"drained":False}
    with out.open("wb") as a, err.open("wb") as b:
        p=sp.Popen([env["WINELOADER"],str(executable),*args],env=env,stdout=a,stderr=b)
        until=monotonic()+180
        try:
            while p.poll() is None:
                if monotonic()>until or out.stat().st_size+err.stat().st_size>LIMIT:
                    raise RuntimeError("bounded runtime or trace cap exceeded")
                if watch:
                    for v in views(ipc("tree")):
                        if v["rect"]["width"]>0 and v["rect"]["height"]>0:
                            record["mapped"]=True
                            record["xdg_rect"]=v["rect"]
                sleep(.05)
            # Scope generation shutdown to exact private prefix; no background writer in final reading.
            record["rc"]=p.returncode
        except Exception as e:
            record["error"]=str(e)
            p.terminate()
        finally:
            for flag in ("-k","-w"):
                q=sp.run([env["WINESERVER"],flag],env=env,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=25)
                if q.returncode:raise RuntimeError("exact prefix cleanup failed")
            p.wait(timeout=10)
            record["drained"]=True
    if prefix.parent != work or not prefix.name.startswith("prefix-") or prefix.is_symlink():
        raise RuntimeError("unsafe prefix cleanup target")
    if prefix.exists():
        shutil.rmtree(prefix)
    if out.stat().st_size+err.stat().st_size>LIMIT:
        raise RuntimeError("trace cap reached")
    return record,out.read_text(errors="replace"),err.read_text(errors="replace")

def main():
    if os.environ.get("RUNNER_ENVIRONMENT")!="github-hosted" or os.environ.get("GITHUB_ACTIONS")!="true":
        raise RuntimeError("hosted only")
    work,logs=map(Path,sys.argv[1:3])
    abi=int(sys.argv[3])
    if abi not in (32,64):raise RuntimeError("invalid ABI")
    outputs=ipc("outputs")
    if len(outputs)!=1 or not outputs[0]["name"].startswith("HEADLESS-"):
        raise RuntimeError("not a private headless output")
    rect=outputs[0]["rect"]
    if rect["x"] or rect["y"] or outputs[0]["scale"]!=1:
        raise RuntimeError("not exact geometry")
    path=work/os.environ["WAYLAND_DISPLAY"]
    if path.parent!=work or not path.is_socket():raise RuntimeError("not private compositor")
    device=Pointer(str(path),rect["width"],rect["height"])
    device.move(10,10)
    sleep(.3)
    if not any(x["type"]=="pointer" for x in ipc("inputs")):
        raise RuntimeError("no independent Wayland pointer")
    result={}
    def save():
        (logs/"results.json").write_text(json.dumps(result,indent=2)+"\n")
    # Clean prefixes separated by mode. Preserve real fault control evidence even when observer fails.
    for mode in ("wait","fault"):
        case=f"pe{abi}-{mode}"
        r,o,e=launch(work,logs,case,work/f"control-{abi}.exe",[mode],work/f"prefix-{case}")
        r["pass"]=r["drained"] and control(o,e,r.get("rc"),abi,mode)
        result[case]=r
        save()
    r,o,e=launch(work,logs,f"observer{abi}",work/"observer.exe",[],work/"prefix-observer",watch=True)
    r.update(observed(o,e,r.get("rc"),r["mapped"],abi))
    result[f"observer{abi}"]=r
    save()
    return int(not all(result[f"pe{abi}-{m}"]["pass"] for m in ("wait","fault")) or r["state"]!="PUMP_ALIVE")
if __name__=="__main__":
    sys.exit(main())
