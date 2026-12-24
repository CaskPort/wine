#!/usr/bin/env python3
import importlib.util
from pathlib import Path
def load(name,file):
    spec=importlib.util.spec_from_file_location(name,Path(__file__).with_name(file))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
x=load("target","wine68-rtsp-timeout-phase.py")
p=load("phase","wine68-combined-mpeg4-phase.py")
for target in x.TARGETS:
    start=x.TARGETS[target][-1]
    frames="".join(f"QUARTZ_FRAME index={i} id={i} pts={start+i*400000} end={start+(i+1)*400000}\n" for i in range(12))
    def mark(n,i,aux=0):return f"PHASE {n} tick={i} hr=00000000 aux={aux}\n"
    text=""
    for i,n in enumerate(p.PHASES):
        if n=="wait.end":text+=frames
        if n=="release.events.begin":text+="QUARTZ_OBS event=1 video=12 vad=11 vspan=4400000 badv=0 other=0\n"
        text+=mark(n,i,1 if n=="wait.end" else 0)
    trace="quartz.dll winedmo.dll\ncreated transform 0x123 codec="+x.TARGETS[target][0]+"\ntransform_drain transform 0x123\n"
    assert x.classify(text,trace,0,target,p)["status"]=="PASS"
    partial="".join(mark(n,i) for i,n in enumerate(p.PHASES[:5]))+frames
    r=x.classify(partial,trace,124,target,p);assert r["status"]=="TIMEOUT" and r["last_phase"]=="wait.begin" and r["exact_frames"]
    assert x.classify(frames,trace,124,target,p)["status"]=="INVALID_PHASE"
    assert not x.classify(partial.replace("index=11 id=11","index=11 id=10"),trace,124,target,p)["exact_frames"]
    for bad in (text.replace("PHASE stop.end","PHASE wrong"),text.replace("aux=1","aux=0"),text.replace("event=1","event=0")):
        try:x.classify(bad,trace,0,target,p)
        except ValueError:pass
        else:raise AssertionError("invalid replay accepted")
print("RTSP target phase controls PASS 2 positive, 2 timeout, 10 negative")
