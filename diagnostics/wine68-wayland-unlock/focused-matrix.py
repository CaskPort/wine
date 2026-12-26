"""Synthetic seat -> Sway -> Wine -> Win32 and OLE. No SendInput or desktop capture."""

import atexit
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
KEYBOARD_ENTER = re.compile(r"wl_keyboard[#@]\d+\.enter\(")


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
    raw = [e for e in rows if e.name == "raw"]
    check(not any(e.name=="raw_error" for e in rows) and len(raw)==1 and
          (raw[0].x,raw[0].y)==expected and raw[0].mask==0 and raw[0].value==0,
          ("relative WM_INPUT",expected,raw))
    ms=stamp & 0xffffffff
    us=stamp*1000
    m=re.findall(r"wl_pointer[#@]\d+\.motion\("+str(ms)+r", ([\-\d.]+), ([\-\d.]+)\)",wire)
    r=re.findall(r"zwp_relative_pointer_v1[#@]\d+\.relative_motion\("+str(us>>32)+r", "+
                 str(us&0xffffffff)+r", ([\-\d.]+), ([\-\d.]+), ([\-\d.]+), ([\-\d.]+)\)",wire)
    check(len(m)==1 and tuple(map(float,m[0]))==surface,("native absolute wire",surface,m))
    check(len(r)==1 and tuple(map(float,r[0]))==expected+expected,("native relative wire",expected,r))
    return {"stamp":stamp,"surface":surface,"client":target,"delta":expected,
            "legacy_count":len(actual),"raw_count":len(raw),"cursor":(cursors[-1].x,cursors[-1].y)}


def buttons(rows, names):
    actual = [e for e in rows if e.name in BUTTONS]
    check([e.name for e in actual] == names.split(), ("sequence", names, actual))
    held = 0
    for e in actual:
        bit = BITS[e.name[0]]
        held = held & ~bit if e.name[1] == "u" else held | bit
        check(e.keys == held and e.mask & 115 == held, ("button state", e, held))
    return actual


def idle(rows):
    moves = [e for e in rows if e.name == "move"]
    ticks = [e for e in rows if e.name == "tick"]
    check(moves and ticks, "no new hover or timer")
    check(not any(e.mask & 115 or e.keys or e.capture for e in moves), ("stuck", moves))
    check(not ticks[-1].keys and not ticks[-1].capture, ticks[-1])


def dropped(rows, accept):
    ends = [e for e in rows if e.name == "end"]
    received = [e for e in rows if e.name in ("payload", "bad_payload")]
    check(len(ends) == 1 and ends[0].value == 0x40100 and ends[0].mask == int(accept),
          ("DoDragDrop result", ends))
    check(len(received) == int(accept), ("Drop count", received))
    if accept:
        e = received[0]
        check(e.name == "payload" and e.value == 1 and 310 <= e.x < 415 and 130 <= e.y < 230,
              ("Drop target/data", e))
        check(rows.index(e) < rows.index(ends[0]), "late Drop")
    else:
        check(any(e.name == "leave" for e in rows), "no DragLeave")


def geometry(before, during, after, resize):
    check(before and during and after, "missing xdg_toplevel")
    x, y, w, h = (b - a for a, b in zip(before, during))
    if resize:
        check(w > 20 and h > 15 and not x and not y, ("no resize", before, during))
    else:
        check(x > 20 and y > 15 and not w and not h, ("no move", before, during))
    check(all(r == during for r in after), ("continued after release", during, after))


def raw_leave_sample(rows,wire,stamp):
    us=stamp*1000
    pattern=(r"zwp_relative_pointer_v1[#@]\d+\.relative_motion\("+
             str(us>>32)+r", "+str(us&0xffffffff)+r", -210\.0+, 0\.0+, -210\.0+, 0\.0+\)")
    matches=list(re.finditer(pattern,wire))
    # The exit packet must be followed by a native leave and frame, not
    # paired with an absolute motion. Raw-only exit does not invent global coordinates.
    sequence=[]
    if len(matches)==1:
        sequence=re.findall(r"wl_pointer[#@]\d+\.(leave|frame|motion|enter)\(",wire[matches[0].end():])[:2]
    raw=[e for e in rows if e.name=="raw"]
    moves=[e for e in rows if e.name=="move"]
    data={"stamp":stamp,"native_sequence":sequence,"relative_wire_count":len(matches),
          "raw":[e._asdict() for e in raw],"legacy_move_count":len(moves)}
    data["status"]="PASS" if (sequence==["leave","frame"] and len(raw)==1 and
        (raw[0].x,raw[0].y,raw[0].mask,raw[0].value)==(-210,0,0,0) and not moves
        and not any(e.name=="raw_error" for e in rows)) else "FAIL"
    return data

def handoff_sample(resize,held_before,held_after,before_tick,before_left,after_rows,final_rows,after_tick):
    transitions=[e.value&3 for e in after_rows+final_rows if e.name=="raw" and e.value&3]
    result={"resize":resize,"held_before_physical_release":held_before,
            "held_after_physical_release":held_after,
            "before_tick":before_tick._asdict() if before_tick else None,
            "raw_left_before_physical_release":before_left,
            "raw_left_through_followup":transitions,
            "after_tick":after_tick._asdict() if after_tick else None}
    result["status"]="PASS" if (held_before and not held_after and before_tick and
        not (before_tick.keys&1) and before_left==[1,2] and transitions==[1,2] and
        after_tick and not after_tick.keys and not after_tick.capture
        and not any(e.name=="raw_error" for e in after_rows+final_rows)) else "FAIL"
    return result


class Matrix:
    def __init__(self, work, logs, bits):
        self.logs = logs
        self.trace = logs / "observer.log"
        outputs = ipc("outputs")
        check(len(outputs) == 1 and outputs[0]["name"].startswith("HEADLESS-"), outputs)
        r = outputs[0]["rect"]
        check(not r["x"] and not r["y"] and outputs[0]["scale"] == 1, outputs)
        path = work / os.environ["WAYLAND_DISPLAY"]
        check(path.parent == work and path.is_socket(), "not the private socket")
        self.p = Pointer(str(path), r["width"], r["height"])
        self.p.move(10, 10)
        sleep(.3)
        devices = ipc("inputs")
        print("seat", ipc("seats"), devices, outputs)
        check(any(d["type"] == "pointer" for d in devices), "no virtual pointer")
        with self.trace.open("wb") as stdout, (logs / "wine.log").open("wb") as stderr:
            self.proc = sp.Popen([os.environ["WINELOADER"], str(work / "observer.exe")],
                                 stdout=stdout, stderr=stderr)
        self.start = 0
        self.wait(lambda: self.event("tick") and rect(), "no native window", 90)
        ready = self.event("ready")
        check(ready and ready.value == bits and self.event("registered") and self.event("registered").mask == 1,
              ("wrong PE or missing exact foreground raw registration", ready, self.event("registered")))
        sleep(.5)
        (logs / "initial.json").write_text(json.dumps(ipc("tree")))
        self.delay = self.event("tick").mask / 1000
        check(0 < self.delay < 3, self.delay)
        x, y, w, h = rect()
        outer,client=self.event("outer"),self.event("client")
        check(outer and client and (outer.mask,outer.value)==(w,h),
              ("Sway/Win32 outer size",rect(),outer,client))
        self.dx,self.dy=client.x-outer.x,client.y-outer.y
        check((self.dx,self.dy)==(self.event("tick").x,self.event("tick").y) and
              0 <= self.dx < 40 and 5 <= self.dy < 80 and client.mask>420 and client.value>240,
              ("Win32 geometry",outer,client))
        print("independent geometry",rect(),outer,client,self.dx,self.dy,ready,self.delay)
        points=[(w//2-self.dx,h//3-self.dy),(144,65),(254,65),(113,87)]
        records=[]
        (logs/"coordinate.json").write_text(json.dumps({"status":"NOT_RUN","samples":records},indent=2))
        for i,point in enumerate(points):
            self.mark()
            surface=(self.dx+point[0],self.dy+point[1])
            stamp=self.p.move(x+surface[0],y+surface[1])
            self.wait(lambda:self.event("move") and self.event("cursor"),"missing coordinate events",3)
            sleep(.25)
            if not i:
                m=self.event("move")
                check(abs(m.x-point[0])<=2 and abs(m.y-point[1])<=2,("entry coordinate",point,m))
                # The sealed raw-focus pre-gate observed pointer-only seat did not establish Wine foreground.
                # Hold one genuine virtual keyboard for the entire matrix, do not inject keys.
                pointer_only=self.event("foreground")
                check(pointer_only and ipc("seats")[0]["capabilities"]==1, "pointer-only setup witness")
                with (logs/"keyboard.log").open("wb") as stream:
                    self.keyboard=sp.Popen(["wtype","-s","600000","-k","F24"],stdout=stream,stderr=stream)
                atexit.register(self.stop_keyboard)
                self.wait(lambda:self.keyboard.poll() is None and ipc("seats")[0]["capabilities"]&2,
                          "no native keyboard",4)
                self.wait(lambda:self.event("foreground") and self.event("foreground").x==1,
                          "no true Win32 foreground after native keyboard enter",4)
                self.wait(lambda:KEYBOARD_ENTER.search((logs/"wine.log").read_text()),
                          "missing native keyboard enter",4)
                self.focus_witness("startup",pointer_only)
                continue
            records.append(coordinate_sample(self.rows(),(logs/"wine.log").read_text(),stamp,
                                             surface,points[i-1],point))
            self.focus_witness("coordinate-"+str(i))
            (logs/"coordinate.json").write_text(json.dumps({"status":"RUNNING","samples":records},indent=2))
        (logs/"coordinate.json").write_text(json.dumps({"status":"PASS","samples":records},indent=2))
        self.mark()

    def stop_keyboard(self):
        if self.keyboard.poll() is None:
            self.keyboard.terminate()
            try:
                self.keyboard.wait(timeout=5)
            except sp.TimeoutExpired:
                self.keyboard.kill()
                self.keyboard.wait(timeout=5)

    def focus_witness(self, stage, prior=None):
        e=self.event("foreground")
        check(self.keyboard.poll() is None and ipc("seats")[0]["capabilities"]==3,
              ("native keyboard lifetime",stage,self.keyboard.poll()))
        check(e and e.x==1,("Win32 foreground",stage,e))
        data={"stage":stage,"foreground":e._asdict()}
        if prior is not None:
            data["pointer_only"]=prior._asdict()
        with (self.logs/"foreground.jsonl").open("a") as f:
            f.write(json.dumps(data)+"\n")

    def rows(self):
        check(self.proc.poll() is None, ("observer exited", self.proc.returncode))
        lines = self.trace.read_text().splitlines(keepends=True)
        rows = []
        for line in lines[self.start:]:
            if line.endswith("\n"):
                name, *args = line.split()
                rows.append(Event(name, *map(int, args)))
        return rows

    def mark(self):
        self.start += len(self.rows())

    def event(self, name):
        return next((e for e in reversed(self.rows()) if e.name == name), None)

    def wait(self, condition, message, limit=1.5):
        end = monotonic() + limit
        while monotonic() < end:
            if condition():
                return
            sleep(.03)
        raise AssertionError(message)

    def move(self, x, y, pause=.1):
        a, b, _, _ = rect()
        stamp=self.p.move(a+self.dx+x, b+self.dy+y)
        sleep(pause)
        return stamp

    def button(self, key, down, pause=.065):
        self.p.button(key, down)
        sleep(pause)

    def hover(self):
        self.mark()
        self.move(144, 65, .15)
        self.move(254, 65, .2)
        idle(self.rows())
        m = self.event("move")
        check(abs(m.x-254) <= 2 and abs(m.y-65) <= 2, ("wrong client point", m))

    def click(self, key, kind):
        self.move(175, 65)
        self.mark()
        self.button(key, True)
        self.button(key, False)
        names = "d u"
        if kind != "single":
            if kind == "slow":
                sleep(self.delay+.15)
            if kind == "apart":
                self.move(290, 65, .04)
            self.button(key, True)
            self.button(key, False)
            names += " 2 u" if kind == "double" else " d u"
        sleep(.15)
        actual = buttons(self.rows(), " ".join(key+x for x in names.split()))
        if key == "R":
            check(sum(e.name == "menu" for e in self.rows()) == len(actual)//2, "context menu")
        if kind != "single":
            gap = (actual[2].stamp-actual[0].stamp) & 0xffffffff
            check((gap > 1000*self.delay) == (kind == "slow"), ("timing", gap))
            if kind == "apart":
                check(abs(actual[2].x-actual[0].x) > 90, ("distance", actual))

    def chord(self):
        self.move(175, 65)
        for k in "LR":
            self.button(k, True)
        self.move(195, 80)
        m = self.event("move")
        for k in "LR":
            self.button(k, False)
        buttons(self.rows(), "Ld Rd Lu Ru")
        check(m and m.keys == 3 and m.mask & 3 == 3, ("chord", m))

    def scroll(self, axis, direction):
        self.move(185, 65)
        self.p.scroll(axis, direction)
        sleep(.25)
        events = [(e.name, e.value) for e in self.rows() if e.name in ("wheel", "hwheel")]
        expected = ("hwheel", direction*120) if axis else ("wheel", -direction*120)
        check(events == [expected], ("wheel", events, expected))

    def drag(self, outside):
        self.move(205, 165)
        self.button("L", True, .2)
        self.move(265, 190)
        if outside:
            self.move(-45, 190, .25)
        self.button("L", False, .25)
        rows = self.rows()
        down, up = buttons(rows, "Ld Lu")
        grab = self.event("grab")
        check(grab and grab.capture and self.event("lost"), "capture lifecycle")
        check(up.capture and (up.x < 0 if outside else abs(up.x-265) <= 2), ("release", up))
        check(any(e.name == "move" and e.capture and e.keys == 1 and e.mask & 1
                  and e.x > down.x+30 for e in rows), "no held motion")

    def ole(self, accept):
        self.move(80, 170)
        self.button("L", True, .22)
        self.move(180, 170)
        self.move(355, 170, .22)
        if not accept:
            self.move(240, 170, .22)
        over = self.event("over")
        self.button("L", False, .25)
        check(self.event("start") and self.event("enter") and over and over.mask & 1
              and over.value == int(accept), ("target while held", over))
        check(abs(over.x-(355 if accept else 240)) <= 2, over)
        dropped(self.rows(), accept)

    def leave(self):
        self.move(165, 65)
        self.mark()
        stamp=self.move(-45,65,.3)
        rows=self.rows()
        wire=(self.logs/"wine.log").read_text()
        data=raw_leave_sample(rows,wire,stamp)
        (self.logs/"leave-raw.json").write_text(json.dumps(data,indent=2)+"\n")
        check(data["status"]=="PASS",("raw-only native exit frame",data))
        check(self.event("exit"), "no WM_MOUSELEAVE")
        self.mark()
        self.move(94, 85)
        m = self.event("move")
        check(m and abs(m.x-94) <= 2, ("reentry", m))

    def window(self, resize):
        before = rect()
        x, y, w, h = before
        if resize:
            candidates = [(x+w-i, y+h-i) for i in range(2, 10)]
            hit = 17  # HTBOTTOMRIGHT
        else:
            candidates = [(x+w//2, y+j) for j in range(self.dy-6, 2, -3)]
            hit = 2  # HTCAPTION
        for a, b in candidates:
            self.mark()
            self.p.move(a, b)
            sleep(.16)
            tick = self.event("tick")
            if tick and tick.value == hit:
                break
        else:
            raise AssertionError(("unverified nonclient hit", hit))
        self.button("L", True, .22)
        for distance in (10, 24, 50):
            self.p.move(a+distance, b+distance)
            sleep(.15)
        sleep(.25)
        during = rect()
        # Diagnostic distinction: host virtual seat still holds L here, but
        # compositor took input ownership via native xdg move/resize + leave.
        # The logical cancellation is not the later physical release.
        held_before="L" in self.p.held
        before_rows=self.rows()
        before_tick=self.event("tick")
        before_left=[e.value&3 for e in before_rows if e.name=="raw" and e.value&3]
        self.button("L", False, .25)
        held_after="L" in self.p.held
        after_rows=self.rows()
        nc = self.event("nc")
        after = [rect()]
        self.mark()
        for dx in (-55, -150, -95):
            self.p.move(a+dx, y+h//3)
            sleep(.23)
            after.append(rect())
        print("geometry", before, during, after, nc)
        final_rows=self.rows()
        result=handoff_sample(resize,held_before,held_after,before_tick,before_left,after_rows,final_rows,self.event("tick"))
        with (self.logs/"moveresize-handoff.jsonl").open("a") as f:
            f.write(json.dumps(result)+"\n")
        check(nc and nc.value == hit and nc.keys == 1, ("nc down", nc))
        geometry(before, during, after, resize)
        idle(final_rows)
        check(result["status"]=="PASS",("logical handoff/physical release",result))

    def run(self):
        cases = [(k+"-"+kind, self.click, (k, kind)) for k in "LRMXY"
                 for kind in (("single", "double") if k in "LRM" else ("single",))]
        cases += [
            ("timeout", self.click, ("L", "slow")), ("distance", self.click, ("L", "apart")),
            ("chord", self.chord, ()), ("leave-reenter", self.leave, ()),
            ("up", self.scroll, (0, -1)), ("down", self.scroll, (0, 1)),
            ("left", self.scroll, (1, -1)), ("right", self.scroll, (1, 1)),
            ("capture", self.drag, (False,)), ("release-outside", self.drag, (True,)),
            ("OLE-copy", self.ole, (True,)), ("OLE-reject", self.ole, (False,)),
            ("caption", self.window, (False,)), ("repeat-caption", self.window, (False,)),
            ("resize", self.window, (True,)),
        ]
        result = {name: "NOT_RUN" for name, _, _ in cases}
        report = self.logs / "result.json"
        report.write_text(json.dumps(result, indent=2))
        for name, fn, args in cases:
            sleep(self.delay+.1)
            try:
                self.focus_witness(name+"-before")
                self.mark()
                print("CASE", name, "start_line", self.start+1)
                fn(*args)
                self.hover()
                self.focus_witness(name+"-after")
                result[name] = "PASS"
            except AssertionError as error:
                result[name] = "FAIL: " + str(error)
                print("tail", self.rows()[-10:])
            finally:
                for key in list(self.p.held):
                    self.button(key, False)
            print(name, result[name])
            report.write_text(json.dumps(result, indent=2))
        return int(any(status != "PASS" for status in result.values()))

    def close(self):
        # Real compositor close (no Win32 synthetic input) and observer process
        # exit. A timeout never counts as a completed matrix.
        windows=list(find(ipc("tree")))
        check(len(windows)==1, "missing sole window before close")
        ident=windows[0].get("id")
        check(isinstance(ident,int) and ident>0, "invalid compositor identity")
        response=json.loads(sp.check_output(["swaymsg","-r",f"[con_id={ident}] kill"],timeout=4))
        check(len(response)==1 and response[0].get("success"), response)
        check(self.proc.wait(timeout=15)==0, "observer nonzero close")
        rows=self.trace.read_text().splitlines()
        for name in ("close","destroy","quit","return"):
            check(sum(r.startswith(name+" ") for r in rows)==1, ("missing close phase",name))
        (self.logs/"close.txt").write_text("OBSERVER_COMPOSITOR_CLOSE_PASS\n")


def test_handoff_witnesses():
    def event(name,x=0,y=0,mask=0,value=0,keys=0,capture=0):
        return Event(name,1,keys,mask,x,y,value,capture)
    wire=("zwp_relative_pointer_v1#25.relative_motion(0, 106697000, -210.00000000, 0.00000000, -210.00000000, 0.00000000)\n"
          "wl_pointer#24.leave(51, wl_surface#3)\nwl_pointer#24.frame()")
    r=event("raw",x=-210)
    for rows,w,expect in [([r],wire,"PASS"),([],wire,"FAIL"),([r,r],wire,"FAIL"),
                          ([r,event("move")],wire,"FAIL"),
                          ([r],wire.replace("leave(","motion("),"FAIL"),
                          ([event("raw",x=-211)],wire,"FAIL")]:
        check(raw_leave_sample(rows,w,106697)["status"]==expect,("exit witness",expect,rows,w))
    tick=event("tick")
    down,up=event("raw",value=1),event("raw",value=2)
    good=dict(resize=False,held_before=True,held_after=False,before_tick=tick,
              before_left=[1,2],after_rows=[down,up],final_rows=[tick],after_tick=tick)
    check(handoff_sample(**good)["status"]=="PASS","handoff positive")
    for bad in [dict(before_left=[1]),dict(final_rows=[up,tick]),dict(held_before=False),
                dict(held_after=True),dict(before_tick=tick._replace(keys=1)),
                dict(after_tick=tick._replace(keys=1)),dict(final_rows=[event("raw_error"),tick])]:
        check(handoff_sample(**(good|bad))["status"]=="FAIL",("handoff negative",bad))
    print("NATIVE_HANDOFF_WITNESS_SELF_TEST 14/14 PASS")


def test_keyboard_wire():
    for line in ("[1947248.940] wl_keyboard#31.enter(15, wl_surface#3, array[0])",
                 "[1930026.680] wl_keyboard#37.enter(15, wl_surface#3, array[0])",
                 "wl_keyboard@42.enter(1, wl_surface@7, array[0])"):
        check(KEYBOARD_ENTER.search(line),("valid native keyboard enter rejected",line))
    for line in ("wl_keyboard#31.leave(17, wl_surface#3)",
                 "wl_pointer#24.enter(13, wl_surface#3, 250, 113)",
                 "wl_keyboard#x.enter(15, wl_surface#3, array[0])",
                 "wl_keyboard#31xenter(15, wl_surface#3, array[0])"):
        check(not KEYBOARD_ENTER.search(line),("invalid native keyboard enter accepted",line))
    print("KEYBOARD_WIRE_SELF_TEST 7/7 PASS")
    test_handoff_witnesses()

if __name__ == "__main__":
    if sys.argv[1:] == ["--self-test"]:
        test_keyboard_wire()
        sys.exit(0)
    if os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        sys.exit("hosted CI only")
    work,logs,bits=Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3])
    names=[k+"-"+kind for k in "LRMXY" for kind in
           (("single","double") if k in "LRM" else ("single",))]
    names += ["timeout","distance","chord","leave-reenter","up","down","left","right",
              "capture","release-outside","OLE-copy","OLE-reject","caption","repeat-caption","resize"]
    check(len(names)==23 and len(set(names))==23, "fixture case inventory")
    (logs/"result.json").write_text(json.dumps(dict.fromkeys(names,"NOT_RUN"),indent=2))
    matrix=Matrix(work,logs,bits)
    try:
        rc=matrix.run()
        matrix.focus_witness("before-close")
        matrix.close()
    finally:
        matrix.stop_keyboard()
    sys.exit(rc)

