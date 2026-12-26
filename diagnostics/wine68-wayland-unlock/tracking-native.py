"""Real headless Sway virtual-pointer tracking discriminators; no injected Win32 input."""
from collections import namedtuple
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
from time import monotonic,sleep
from seat import Pointer

Event=namedtuple("Event","name tag stamp tid hwnd value x y tracked")
class EvidenceError(RuntimeError):pass
def require(ok,label):
    if not ok: raise EvidenceError(str(label))
def ipc(kind):
    return json.loads(sp.check_output(["swaymsg","-r","-t","get_"+kind],timeout=4))
def view(tree):
    if tree.get("name")=="CaskTrackingObserver" and tree.get("shell")=="xdg_shell": yield tree
    for item in tree.get("nodes",[])+tree.get("floating_nodes",[]):yield from view(item)
def rect():
    v=list(view(ipc("tree")))
    return v[0]["rect"] if len(v)==1 else None

def exit_wire(wire,stamp,delta):
    us=stamp*1000
    pattern=(r"zwp_relative_pointer_v1[#@]\d+\.relative_motion\("+str(us>>32)+r", "+
             str(us&0xffffffff)+r", ([\-\d.]+), ([\-\d.]+), ([\-\d.]+), ([\-\d.]+)\)")
    matches=list(re.finditer(pattern,wire))
    if len(matches)!=1 or tuple(map(float,matches[0].groups()))!=tuple(delta)*2:return None
    next_events=re.findall(r"wl_pointer[#@]\d+\.(leave|frame|motion|enter)\(",wire[matches[0].end():])[:2]
    if next_events!=["leave","frame"]:return None
    leave=re.search(r"wl_pointer[#@](\d+)\.leave\(\d+, wl_surface[#@](\d+)\)",wire[matches[0].end():])
    return tuple(map(int,leave.groups())) if leave else None

def enter_wire(wire,expected):
    pattern=r"wl_pointer[#@](\d+)\.enter\(\d+, wl_surface[#@](\d+), ([\-\d.]+), ([\-\d.]+)\)"
    rows=re.findall(pattern,wire)
    return [(int(ptr),int(surface)) for ptr,surface,x,y in rows
            if abs(float(x)-expected[0])<=2 and abs(float(y)-expected[1])<=2]

def self_test():
    wire=("zwp_relative_pointer_v1#25.relative_motion(0, 106697000, -210.00000000, 0.00000000, -210.00000000, 0.00000000)\n"
          "wl_pointer#24.leave(51, wl_surface#3)\nwl_pointer#24.frame()")
    require(exit_wire(wire,106697,(-210,0)),"exit positive")
    for bad in (wire.replace("106697000","106697001"),wire.replace("leave(","motion("),
                wire+wire,wire.replace("-210","-211")):
        require(not exit_wire(bad,106697,(-210,0)),"exit negative")
    entry="wl_pointer#24.enter(52, wl_surface#3, 189.00000000, 95.00000000)"
    require(enter_wire(entry,(189,95))==[(24,3)],"entry positive")
    require(not enter_wire(entry,(194,95)),"entry negative")
    print("TRACKING_WIRE_SELF_TEST 7/7 PASS")


class Gate:
    def __init__(self,work,logs,bits):
        self.work,self.logs=work,logs
        self.trace=logs/"observer.log"
        self.wire=logs/"wine.log"
        self.keyboard=None
        self.proc=None
        self.seq=0
        self.report={}
        self.hwnd={}
        self.tid={}
        self.last=None
        outputs=ipc("outputs")
        require(len(outputs)==1 and outputs[0]["name"].startswith("HEADLESS-"),outputs)
        out=outputs[0]["rect"]
        require(not out["x"] and not out["y"] and outputs[0]["scale"]==1,"private identity output")
        socket=work/os.environ["WAYLAND_DISPLAY"]
        require(socket.parent==work and socket.is_socket(),"private seat socket")
        self.p=Pointer(str(socket),out["width"],out["height"])
        self.p.move(10,10)
        sleep(.3)
        with self.trace.open("wb") as stdout,self.wire.open("wb") as stderr:
            self.proc=sp.Popen([os.environ["WINELOADER"],str(work/"observer.exe")],cwd=work,stdout=stdout,stderr=stderr)
        self.wait(lambda:rect() and len({e.tag for e in self.rows() if e.name=="ready"})==3,90,"mapped parent and both children")
        for e in self.rows():
            if e.name=="ready":
                require(e.value==bits,("ABI",e))
                self.hwnd[e.tag]=e.hwnd;self.tid[e.tag]=e.tid
                if e.tag==0:self.dx,self.dy=e.x,e.y
                else:require(e.tracked==self.hwnd.get(0),("child ownership",e))
        require(self.tid[0]==self.tid[1] and self.tid[0]!=self.tid[2],"same/cross thread distinction")
        self.r=rect()
        size=next(e for e in self.rows() if e.name=="size")
        require(self.r["width"]>590 and self.r["height"]>390 and size.x>500 and size.y>300,("size",self.r,size))
        self.center={0:(250,60),1:(100,180),2:(360,180)}
        self.outside=(self.r["x"]-55,self.r["y"]+100)
        require(self.outside[0]>0,"outside location")
        self.move_inside(0)
        px,py=self.inside_pos(0)
        first_enter=enter_wire(self.wire.read_text(),(px+3-self.r["x"],py-self.r["y"]))
        require(len(first_enter)==1,("initial native root surface",first_enter))
        self.surface_id=first_enter[0]
        with (logs/"keyboard.log").open("wb") as stream:
            self.keyboard=sp.Popen(["wtype","-s","600000","-k","F24"],stdout=stream,stderr=stream)
        self.wait(lambda:ipc("seats")[0]["capabilities"]==3 and self.keyboard.poll() is None,4,"native keyboard capability")
        self.wait(lambda:re.search(r"wl_keyboard[#@]\d+\.enter\(",self.wire.read_text()),4,"native enter")
        self.verify_point(0)
        (logs/"identity.json").write_text(json.dumps(dict(hwnd=self.hwnd,tid=self.tid,rect=self.r,dx=self.dx,dy=self.dy,native_pointer_surface=self.surface_id),indent=2))

    def rows(self,start=0):
        require(self.proc is not None and self.proc.poll() is None,("observer died",None if self.proc is None else self.proc.returncode))
        lines=self.trace.read_text().splitlines(keepends=True)
        return [Event(name,*map(int,args)) for name,*args in (s.split() for s in lines[start:] if s.endswith("\n"))]

    def wait(self,condition,limit,label):
        stop=monotonic()+limit
        while monotonic()<stop:
            value=condition()
            if value:return value
            sleep(.02)
        raise EvidenceError(label)

    def send(self,tag,op,value=0,delay=0,wait=True):
        self.seq+=1;seq=self.seq
        n=len(self.rows())
        path=self.work/f"cmd{tag}"
        tmp=path.with_suffix(".tmp")
        tmp.write_text(f"{seq} {op} {value} {delay}\n")
        tmp.replace(path)
        if wait:
            self.wait(lambda:any(e.name=="ack" and e.tag==tag and e.value==seq for e in self.rows(n)),4,("ack",tag,op,seq))
            rows=self.rows(n)
            require(not any(e.name.endswith("_error") for e in rows),("command error",rows))
            return rows
        return seq,n

    def query(self,tag):
        rows=self.send(tag,"query")
        return next(e for e in reversed(rows) if e.name=="query" and e.tag==tag)
    def cancel(self):
        self.send(0,"cancel")
        self.send(2,"cancel")
        for tag in (0,2):
            require(not self.query(tag).value&3,("tracking not canceled",tag))
    def verify_point(self,tag):
        rows=self.send(tag,"point")
        point=next(e for e in rows if e.name=="point")
        fg=next(e for e in rows if e.name=="foreground")
        require(point.tracked==self.hwnd[tag] and point.value==self.tid[tag],("actual target owner",tag,point))
        require(fg.tracked==self.hwnd[0],("foreground",fg))
        return point._asdict()
    def host_move(self,x,y):
        previous=self.last
        stamp=self.p.move(x,y)
        self.last=(x,y)
        return stamp,previous
    def inside_pos(self,tag,nc=False):
        if nc:return self.r["x"]+self.r["width"]//2,self.r["y"]+self.dy-6
        x,y=self.center[tag]
        return self.r["x"]+self.dx+x,self.r["y"]+self.dy+y
    def move_inside(self,tag,nc=False):
        pos=self.inside_pos(tag,nc)
        n=len(self.rows())
        self.host_move(pos[0]+3,pos[1])
        sleep(.05)
        self.host_move(*pos)
        kind="ncmove" if nc else "move"
        e=self.wait(lambda:next((e for e in reversed(self.rows(n)) if e.tag==tag and e.name==kind),None),3,("native target move",tag,nc))
        if nc:require(e.value==2,("expected HTCAPTION",e))
        sleep(.15)
        return self.verify_point(tag) if self.keyboard else None
    def native_leave(self,wait=True):
        start=len(self.wire.read_text())
        stamp,prev=self.host_move(*self.outside)
        require(prev is not None and prev!=self.outside,"host exit from inside only")
        delta=(self.outside[0]-prev[0],self.outside[1]-prev[1])
        def witness():
            return exit_wire(self.wire.read_text()[start:],stamp,delta)==self.surface_id
        token={"stamp":stamp,"delta":delta,"start":start}
        if wait:
            self.wait(witness,.9,("no matched native exit",token))
            token["native_exit"]=True
        else:token["verify"]=witness
        return token
    def reentry(self,tag,nc=False):
        start=len(self.wire.read_text())
        stamp,_=self.host_move(*self.inside_pos(tag,nc))
        expected=(self.inside_pos(tag,nc)[0]-self.r["x"],self.inside_pos(tag,nc)[1]-self.r["y"])
        def witness():
            return enter_wire(self.wire.read_text()[start:],expected)
        matched=self.wait(witness,.9,("native reentry",expected))
        require(len(matched)==1,("ambiguous native reentry",matched))
        if hasattr(self,"surface_id"):require(matched[0]==self.surface_id,("wrong root surface",matched,self.surface_id))
        else:self.surface_id=matched[0]
        return stamp
    def arm(self,tag,flags=2,delay=400):
        rows=self.send(tag,"arm",flags,delay)
        require(any(e.name=="armed" for e in rows),"TrackMouseEvent API failure")
        return next(e for e in reversed(rows) if e.name=="query")
    def evidence(self,tag,start,want_nc=False):
        rows=self.rows(start)
        target=[e._asdict() for e in rows if e.tag==tag and e.name in ("leave","ncleave","hover","nchover")]
        leave=sum(e["name"]==("ncleave" if want_nc else "leave") for e in target)
        other=sum(e["name"]==("leave" if want_nc else "ncleave") for e in target)
        hover=sum(e["name"] in ("hover","nchover") for e in target)
        return dict(notifications=target,leave=leave,other=other,hover=hover,
                    tracking=self.query(tag)._asdict())
    def normal(self,tag,nc=False,hover=False):
        self.cancel()
        owner=self.move_inside(tag,nc)
        n=len(self.rows())
        flags=2|(16 if nc else 0)|(1 if hover else 0)
        arm=self.arm(tag,flags,700 if hover else 400)
        require(arm.tracked==self.hwnd[tag] and arm.value&flags==flags,("prior tracking armed",arm))
        root=self.query(0)
        cross=self.query(2)
        require((root.tracked==self.hwnd[tag] and root.value&2) if tag!=2 else not root.value&3,("root query ownership",root))
        require((cross.tracked==self.hwnd[tag] and cross.value&2) if tag==2 else not cross.value&3,("cross query ownership",cross))
        token=self.native_leave()
        sleep(.9 if hover else .45)
        data=self.evidence(tag,n,nc)
        data.update(owner=owner,initial_tracking=arm._asdict(),root_query=root._asdict(),cross_query=cross._asdict(),exit=token)
        # Repeated outside motion cannot generate further notifications without rearm.
        self.host_move(self.outside[0]-5,self.outside[1]+5)
        sleep(.25)
        data["repeated"]=self.evidence(tag,n,nc)
        data["status"]="PASS" if (data["leave"]==1 and data["other"]==data["hover"]==0
           and not data["tracking"]["value"]&3 and data["repeated"]["leave"]==1) else "FAIL"
        return data
    def registration_after(self,tag):
        self.cancel();self.move_inside(tag);token=self.native_leave()
        sleep(.2)
        outside_point=next(e for e in self.send(tag,"point") if e.name=="point")
        n=len(self.rows())
        arm=self.arm(tag)
        sleep(.3)
        data=self.evidence(tag,n)
        data.update(exit=token,arm_query=arm._asdict(),outside_win32_point=outside_point._asdict())
        data["status"]="PASS" if data["leave"]==1 and data["other"]==0 and not arm.value&3 and not data["tracking"]["value"]&3 else "FAIL"
        return data
    def quick(self,tag,blocked):
        self.cancel();self.move_inside(tag)
        n=len(self.rows())
        arm=self.arm(tag)
        require(arm.tracked==self.hwnd[tag] and arm.value&2,"prior tracking armed")
        if blocked:
            seq,before=self.send(tag,"block",1500,wait=False)
            self.wait(lambda:any(e.name=="blocked" and e.tag==tag and e.value==seq for e in self.rows(before)),3,"blocked UI owner")
            token=self.native_leave()
            entry=self.reentry(tag)
            require(not any(e.name=="unblocked" and e.tag==tag and e.value==seq for e in self.rows(before)),"owner resumed before native reentry")
            self.wait(lambda:any(e.name=="unblocked" and e.tag==tag and e.value==seq for e in self.rows(before)),3,"owner unblocked")
        else:
            token=self.native_leave(wait=False)
            sleep(.02)
            entry=self.reentry(tag)
            self.wait(token.pop("verify"),.9,"rapid native exit evidence")
            token["native_exit"]=True
            require(0<entry-token["stamp"]<=150,("not a rapid exit",entry,token))
        sleep(.45)
        data=self.evidence(tag,n)
        data.update(exit=token,entry_stamp=entry,blocked=blocked,initial_tracking=arm._asdict())
        data["status"]="PASS" if data["leave"]==1 and data["other"]==0 and not data["tracking"]["value"]&3 else "FAIL"
        return data
    def unsolicited(self):
        self.cancel();self.move_inside(1)
        n=len(self.rows());token=self.native_leave();self.reentry(1);sleep(.45)
        events=[e._asdict() for e in self.rows(n) if e.name in ("leave","ncleave","hover","nchover")]
        return dict(exit=token,notifications=events,status="PASS" if not events else "FAIL")
    def capture_control(self):
        self.cancel();self.move_inside(1)
        self.send(1,"capture",1)
        n=len(self.rows())
        self.p.button("L",True)
        self.wait(lambda:any(e.name=="capture" and e.tag==1 and e.value==1 for e in self.rows(n)),3,"capture acquired")
        arm=self.arm(1)
        require(arm.tracked==self.hwnd[1] and arm.value&2,"capture tracking")
        wire_start=len(self.wire.read_text())
        stamp,_=self.host_move(*self.outside)
        sleep(.4)
        wire=self.wire.read_text()[wire_start:]
        require(re.search(r"wl_pointer[#@]\d+\.(?:motion\("+str(stamp&0xffffffff)+r",|leave\()",wire),"native captured movement witness")
        during=self.evidence(1,n)
        self.p.button("L",False);sleep(.35)
        self.wait(lambda:any(e.name=="up" and e.tag==1 for e in self.rows(n)),3,"capture release")
        self.send(1,"capture",0)
        after=self.evidence(1,n)
        return dict(status="OBSERVED",native_stamp=stamp,native_leave=bool(re.search(r"wl_pointer[#@]\d+\.leave\(",wire)),
                    during=during,after=after)
    def run(self):
        cases=[("unsolicited",self.unsolicited,()),("parent",self.normal,(0,)),
               ("same-thread-child",self.normal,(1,)),("cross-thread-child",self.normal,(2,)),
               ("registration-after-leave",self.registration_after,(0,)),
               ("rapid-reentry",self.quick,(0,False)),("delayed-parent-pump",self.quick,(0,True)),
               ("delayed-child-pump",self.quick,(2,True)),("nonclient",self.normal,(0,True)),
               ("hover-cancel",self.normal,(1,False,True)),("capture-observe",self.capture_control,())]
        self.report={name:{"status":"NOT_RUN"} for name,_,_ in cases}
        self.save()
        for name,fn,args in cases:
            try:
                self.report[name]=fn(*args)
            except EvidenceError as e:
                self.report[name]={"status":"EVIDENCE_ERROR","detail":str(e)}
            finally:
                for key in list(self.p.held):self.p.button(key,False)
                self.save()
        return int(any(x["status"] not in ("PASS","OBSERVED") for x in self.report.values()))
    def save(self):
        (self.logs/"tracking.json").write_text(json.dumps(self.report,indent=2)+"\n")
    def close(self):
        if self.keyboard and self.keyboard.poll() is None:
            self.keyboard.terminate()
            self.keyboard.wait(timeout=5)
        if self.proc and self.proc.poll() is None:
            self.seq+=1
            path=self.work/"cmd0"
            path.write_text(f"{self.seq} quit\n")
            require(self.proc.wait(timeout=10)==0,"observer close")

if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:
        self_test();sys.exit(0)
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted","hosted only")
    gate=Gate(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
    try:rc=gate.run()
    finally:gate.close()
    sys.exit(rc)
