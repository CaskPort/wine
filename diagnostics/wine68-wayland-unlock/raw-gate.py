"""Synthetic seat -> Sway -> Wine -> Win32 and OLE. No SendInput or desktop capture."""

from collections import namedtuple
import json
import os
import re
from pathlib import Path
import subprocess as sp
import sys
from time import monotonic, sleep

from seat import Pointer

Event = namedtuple("Event", "name stamp keys mask x y value capture")
BITS = dict(L=1, R=2, M=16, X=32, Y=64)
BUTTONS = {k+s for k in BITS for s in "du2"}


def check(test, detail):
    if not test:
        raise AssertionError(str(detail))


def ipc(kind):
    return json.loads(sp.check_output(["swaymsg", "-r", "-t", "get_" + kind], timeout=4))


def find(view):
    if view.get("name") == "CaskMouseObserver" and view.get("shell") == "xdg_shell":
        yield view
    for child in view.get("nodes", []) + view.get("floating_nodes", []):
        yield from find(child)


def rect():
    views = list(find(ipc("tree")))
    if len(views) != 1:
        return None
    v = views[0]
    r = v["rect"]
    return tuple(r[k] for k in ("x", "y", "width", "height"))


def coordinate_sample(rows, wire, stamp, surface, start, target):
    expected = tuple(b-a for a,b in zip(start,target))
    actual = [e for e in rows if e.name == "move"]
    check(actual and all(abs(e.x-target[0])<=2 and abs(e.y-target[1])<=2 for e in actual),
          ("legacy motion",target,actual))
    cursors = [e for e in rows if e.name == "cursor"]
    check(cursors and abs(cursors[-1].x-target[0])<=2 and abs(cursors[-1].y-target[1])<=2,
          ("GetCursorPos",target,cursors[-1:]))
    ms=stamp & 0xffffffff
    us=stamp*1000
    m=re.findall(r"wl_pointer[#@]\d+\.motion\("+str(ms)+r", ([\-\d.]+), ([\-\d.]+)\)",wire)
    r=re.findall(r"zwp_relative_pointer_v1[#@]\d+\.relative_motion\("+str(us>>32)+r", "+
                 str(us&0xffffffff)+r", ([\-\d.]+), ([\-\d.]+), ([\-\d.]+), ([\-\d.]+)\)",wire)
    check(len(m)==1 and tuple(map(float,m[0]))==surface,("native absolute wire",surface,m))
    check(len(r)==1 and tuple(map(float,r[0]))==expected+expected,("native relative wire",expected,r))
    raw = [e for e in rows if e.name == "raw"]
    check(not any(e.name=="raw_error" for e in rows) and len(raw)==1 and
          (raw[0].x,raw[0].y)==expected and raw[0].mask==0 and raw[0].value==0,
          ("relative WM_INPUT",expected,raw))
    return {"stamp":stamp,"surface":surface,"client":target,"delta":expected,
            "legacy_count":len(actual),"raw_count":len(raw),"cursor":(cursors[-1].x,cursors[-1].y)}


class GatePointer(Pointer):
    def frame(self, opcode, *args):
        self.last_stamp=super().frame(opcode,*args)
        return self.last_stamp

class Gate:
    def __init__(self, work, logs, bits):
        self.logs, self.trace = logs, logs/"observer.log"
        self.report = {"registration":"NOT_RUN","pointer_only_focus":"NOT_RUN","foreground":"NOT_RUN","button":"NOT_RUN","motion":"NOT_RUN","matrix":"NOT_RUN"}
        self.save()
        self.keyboard=None
        self.proc=None
        self.start=0
        self.bits=bits
        outputs=ipc("outputs")
        check(len(outputs)==1 and outputs[0]["name"].startswith("HEADLESS-"), outputs)
        r=outputs[0]["rect"]
        check(not r["x"] and not r["y"] and outputs[0]["scale"]==1, outputs)
        path=work/os.environ["WAYLAND_DISPLAY"]
        check(path.parent==work and path.is_socket(),"private socket")
        self.p=GatePointer(str(path),r["width"],r["height"])
        self.p.move(10,10)
        sleep(.3)
        check(ipc("seats")[0]["capabilities"]==1, "pointer-only start required")
        with self.trace.open("wb") as stdout,(logs/"wine.log").open("wb") as stderr:
            self.proc=sp.Popen([os.environ["WINELOADER"],str(work/"observer.exe")],stdout=stdout,stderr=stderr)
        self.wait(lambda:self.event("tick") and rect(),90,"no mapped observer")
        check(self.event("ready").value==bits and self.event("registered").mask==1,"PE or registration witness")
        self.report["registration"]="PASS"
        x,y,w,h=rect()
        outer,client=self.event("outer"),self.event("client")
        check(outer and client and (outer.mask,outer.value)==(w,h),"geometry mismatch")
        self.dx,self.dy=client.x-outer.x,client.y-outer.y
        self.origin=(x,y)
        self.point=(w//2-self.dx,h//3-self.dy)
        self.move(self.point)
        self.wait(lambda:self.event("move") and self.event("cursor"),3,"no entry")
        sleep(.25)
        self.report["pointer_only_focus"]=self.event("foreground")._asdict()
        self.save()

    def save(self):
        (self.logs/"raw-gate.json").write_text(json.dumps(self.report,indent=2)+"\n")

    def rows(self):
        check(self.proc.poll() is None,("observer exited",self.proc.returncode))
        return [Event(name,*map(int,args)) for name,*args in
                (line.split() for line in self.trace.read_text().splitlines(keepends=True)[self.start:] if line.endswith("\n"))]

    def event(self,name):
        return next((e for e in reversed(self.rows()) if e.name==name),None)

    def mark(self):
        self.start+=len(self.rows())

    def wait(self,condition,limit,label):
        end=monotonic()+limit
        while monotonic()<end:
            if condition():return
            sleep(.03)
        raise AssertionError(label)

    def move(self,point):
        check(rect()[:2]==self.origin,"window moved unexpectedly")
        return self.p.move(self.origin[0]+self.dx+point[0],self.origin[1]+self.dy+point[1])

    def focus(self):
        e=self.event("foreground")
        return e and e.x==1

    def require_focus(self):
        self.wait(self.focus,4,"no Win32 foreground HWND")
        sleep(.15)
        check(self.focus(),"foreground lost")

    def run(self):
        # Do not force Win32 focus, add INPUTSINK or send synthetic Win32 input.
        if not self.focus():
            self.mark()
            with (self.logs/"keyboard.log").open("wb") as log:
                self.keyboard=sp.Popen(["wtype","-s","20000","-k","F24"],stdout=log,stderr=log)
            self.wait(lambda:self.keyboard.poll() is None and ipc("seats")[0]["capabilities"]&2,4,"no native keyboard capability")
            self.wait(lambda:"wl_keyboard" in (self.logs/"wine.log").read_text(),4,"no keyboard wire")
            try:
                self.wait(self.focus,2,"keyboard did not establish Win32 foreground")
            except AssertionError:
                pass
            self.report["keyboard_only_focus"]=self.event("foreground")._asdict()
            self.save()
            if not self.focus():
                # One real center click as an activation attempt; never count it as button positive.
                self.p.button("L",True)
                sleep(.15)
                self.p.button("L",False)
            self.report["keyboard_seat"]=ipc("seats")
        self.require_focus()
        self.report["foreground"]=self.event("foreground")._asdict()
        self.save()
        self.mark()
        self.p.button("M",True)
        down_ms=self.p.last_stamp & 0xffffffff
        sleep(.15)
        self.p.button("M",False)
        up_ms=self.p.last_stamp & 0xffffffff
        sleep(.3)
        rows=self.rows()
        self.report["button_rows"]=[e._asdict() for e in rows]
        raw=[e for e in rows if e.name=="raw"]
        wire=(self.logs/"wine.log").read_text()
        button_wire=re.findall(r"wl_pointer[#@]\d+\.button\(\d+, (\d+), 274, ([01])\)",wire)
        self.report["middle_button_wire"]=button_wire
        wire_ok=any(int(ms)==down_ms and state=="1" for ms,state in button_wire) and any(int(ms)==up_ms and state=="0" for ms,state in button_wire)
        self.report["button"]="PASS" if (not any(e.name=="raw_error" for e in rows)
            and [e.value for e in raw]==[0x10,0x20] and all(e.mask==0 and e.x==e.y==0 for e in raw)
            and wire_ok and [e.name for e in rows if e.name in BUTTONS]==["Md","Mu"]
            and self.focus() and not self.event("tick").keys and not self.event("tick").capture) else "FAIL"
        self.save()
        # Still measure same motion after a failed button positive; label shared failure separately.
        self.mark()
        target=(144,65)
        stamp=self.move(target)
        sleep(.4)
        rows=self.rows()
        wire=(self.logs/"wine.log").read_text()
        self.report["motion_rows"]=[e._asdict() for e in rows]
        self.report["motion_stamp"]=stamp
        self.report["server_hardware_request_lines"]=[line for line in wire.splitlines() if "send_hardware_message(" in line or "queue_rawinput_message" in line][-120:]
        try:
            check(self.focus(),"foreground lost during motion")
            self.report["motion_sample"]=coordinate_sample(rows,wire,stamp,(self.dx+target[0],self.dy+target[1]),self.point,target)
            self.report["motion"]="PASS"
        except AssertionError as e:
            self.report["motion"]="FAIL: "+str(e)
        self.save()
        return int(self.report["button"]!="PASS" or self.report["motion"]!="PASS")

    def close(self):
        if self.keyboard and self.keyboard.poll() is None:
            self.keyboard.terminate()
            self.keyboard.wait(timeout=5)
        for key in list(self.p.held): self.p.button(key,False)

if __name__=="__main__":
    check(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted","hosted only")
    g=None
    try:
        g=Gate(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
        sys.exit(g.run())
    except Exception as e:
        if g:
            g.report["error"]=str(e)
            g.save()
        raise
    finally:
        if g: g.close()
