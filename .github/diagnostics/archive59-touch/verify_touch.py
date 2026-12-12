"""Validate single-drag observation only, never compositor provenance on its own."""
from pathlib import Path
import sys
def require(cond,reason):
    if not cond: raise ValueError(reason)

def verify(s,arch):
    lines=[r.split() for r in s.splitlines()]
    require(len(lines)>=8 and len(lines[0])==6 and lines[0][0]=="READY","missing ready")
    bits,ox,oy,w,h=map(int,lines[0][1:])
    require(bits==arch and bits in [32,64] and (w,h)==(640,480),"arch/client geometry")
    require(lines[-1]==["END","1","1","settled"],"missing/truncated release or timeout")
    lanes={"POINTER":[],"TOUCH":[]}
    for seq,row in enumerate(lines[1:-1],1):
        require(len(row) in (7,8) and row[0] in lanes and row[1]==str(seq),"trace gap/error")
        lane,_,kind,pid,x,y,*rest=row
        require(kind in ("DOWN","MOVE","UP"),"unknown event")
        if lane=="POINTER":
            require(rest==["2","1"],"PT_TOUCH not proven")
            require(int(pid)>1,"invalid pointer ID or mouse")
            pos=(int(x)-ox,int(y)-oy)
        else:
            require(len(rest)==1 and int(rest[0])&7=={"DOWN":2,"MOVE":1,"UP":4}[kind],"touch flags")
            pos=(int(x)/100-ox,int(y)/100-oy)
        lanes[lane].append((kind,int(pid),pos))
    # Same physical contact within each lane; never require backend and client IDs to coincide.
    def close(pt,q):
        return abs(pt[0]-q[0])<=2 and abs(pt[1]-q[1])<=2
    for lane,events in lanes.items():
        require(len(events)>2 and events[0][0]=="DOWN" and events[-1][0]=="UP",lane+" incomplete")
        require(len({e[1] for e in events})==1,lane+" ID discontinuity")
        require(all(e[0]=="MOVE" for e in events[1:-1]),lane+" duplicate contact")
        require(close(events[0][2],(100,100)) and close(events[-1][2],(320,240)),lane+" endpoints")
        require(any(close(e[2],(320,240)) for e in events[1:-1]),lane+" no displaced move")
        require(all(close(e[2],(100,100)) or close(e[2],(320,240)) for e in events),lane+" stray move")
    return "observations match; upstream provenance must be verified separately"

def selftest():
    good="""READY 64 0 0 640 480
POINTER 1 DOWN 7 100 100 2 1
TOUCH 2 DOWN 7 10000 10000 10
POINTER 3 MOVE 7 320 240 2 1
TOUCH 4 MOVE 7 32000 24000 9
POINTER 5 UP 7 320 240 2 1
TOUCH 6 UP 7 32000 24000 4
END 1 1 settled"""
    verify(good,64)
    verify(good.replace("64 ","32 "),32)
    for source,replacement in [
            ("MOVE 7 320 240","MOVE 7 100 100"), ("2 1\nTOUCH","0 0\nTOUCH"),
            ("2 1\nTOUCH","4 1\nTOUCH"), (" 7 "," 1 "), (" 7 "," 0 "),
            ("TOUCH 6 UP","TOUCH 6 MOVE"), ("TOUCH 4 MOVE 7","TOUCH 4 MOVE 9"),
            ("END 1 1 settled","END 1 1 timeout"),("READY 64","READY 32"),
            ("32000 24000 9","10000 10000 9"), ("POINTER 5","POINTER 6"),
            ("TOUCH 2 DOWN 7 10000 10000 10",""),("32000 24000 4","32000 24000 2")]:
        bad=good.replace(source,replacement)
        require(bad!=good,"bad test")
        try: verify(bad,64)
        except ValueError: continue
        raise AssertionError(source)
    print("2 architecture controls, 13 negative vectors rejected; parser only")

if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]: selftest()
    else: print(verify(Path(sys.argv[1]).read_text(),int(sys.argv[2])))
