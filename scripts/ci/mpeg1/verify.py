"""Strict archived Wine #59 PE64 Quartz/FFmpeg positive-arm verifier."""
import json
import re
import sys
from pathlib import Path

OBS = re.compile(r"QUARTZ_OBS event=(\d+) video=(\d+) vad=(\d+) vspan=(\d+) badv=(\d+) red=(\d+) blue=(\d+) audio=(\d+) aad=(\d+) aspan=(\d+) bada=(\d+) peak=(\d+) rising=(\d+)")
FRESH = re.compile(r"\btrace:dmo:[^ \t]*\s+created transform (?:0x)?([0-9a-fA-F]+) codec=(\w+)\s*$")
INPUT = re.compile(r"\btrace:dmo:[^ \t]*\s+transform (?:0x)?([0-9a-fA-F]+) size (\d+) pts (-?\d+) flags ")
def check(ok, reason):
    if not ok:
        raise ValueError(reason)
def source_check(probe):
    s = sorted(probe["streams"], key=lambda x:x['codec_type'])
    check(len(s)==2, "stream_count")
    a, v = s
    check((a["codec_type"], a["codec_name"], int(a["sample_rate"]), int(a["channels"]))==
          ("audio","mp2",44100,1) and int(a["nb_read_frames"])>=65, "audio_source")
    check((v["codec_type"], v["codec_name"], v["width"], v["height"], v["avg_frame_rate"])==
          ("video","mpeg1video",160,120,"25/1") and int(v["nb_read_frames"])==50, "video_source")
    check(probe["format"]["format_name"]=="mpeg", "not_program_stream")
def verify(stdout,trace):
    lines = [s for s in stdout.splitlines() if s.strip()]
    check(len(lines)==1, "observer_count")
    m=OBS.fullmatch(lines[0])
    check(m is not None,"observer_syntax")
    event,v,va,vs,bv,r,b,a,aa,ts,ba,peak,rising=map(int,m.groups())
    check(event==1, "no_EC_COMPLETE")
    check(40<=v<=51 and 35<=va<v and 15000000<=vs<=22000000 and bv==0, "video_progress")
    check(16<=r<=27 and 16<=b<=27 and r+b<=v, "incorrect_color_order")
    check(10<=a<=250 and 8<=aa<a and 14000000<=ts<=23000000 and ba==0, "audio_progress")
    check(1000<=peak<=9000 and 1500<=rising<=2100,"missing_997_Hz_tone")
    check("winegstreamer.dll" not in trace.lower(),"cross_backend")
    active={}; samples={}
    for line in trace.splitlines():
        m=FRESH.search(line)
        if m:
            key=int(m[1],16)
            check(key!=0,"null_transform")
            active[key]=m[2]
            samples[key]=[]
        m=INPUT.search(line)
        if m and int(m[2])>0:
            key=int(m[1],16)
            if key in samples: samples[key].append(int(m[3]))
    def witness(names):
        return any(name in names and len(samples[key])>=10 and len(set(samples[key]))>=5
                   for key,name in active.items())
    check(witness({"mpeg1video"}),"missing_mpeg1_transform_input")
    check(witness({"mp2","mp2float"}),"missing_mp2_transform_input")
    return lines[0]+"\nQUARTZ_AV_PROGRESS arch=PE64 path=DirectShow/MPEG1Splitter/winedmo codecs=mpeg1video,mp2 sinks=RGB32,PCM16\n"
def inspect_frames(stdout,trace):
    lines=stdout.splitlines()
    summary=verify("\n".join(s for s in lines if not s.startswith("QUARTZ_FRAME ")),trace)
    rows=[re.fullmatch(r"QUARTZ_FRAME index=(\d+) id=(\d+) pts=(-?\d+) end=(-?\d+)",s) for s in lines if s.startswith("QUARTZ_FRAME ")]
    check(all(rows) and int(OBS.match(summary)[2])==len(rows),"bad_frame_trace")
    ids=[int(m[2]) for m in rows]
    times=[int(m[3]) for m in rows]
    check([int(m[1]) for m in rows]==list(range(len(rows))),"bad_index")
    missing=sorted(set(range(50))-set(ids))
    print(summary.strip())
    print("MPEG_IDS",ids,"missing",missing,"repeat_pts",[i for i,t in enumerate(times) if i and times[i-1]==t])
    return ids==list(range(50))
def selftest():
    o="QUARTZ_OBS event=1 video=49 vad=48 vspan=19200000 badv=0 red=25 blue=24 audio=75 aad=74 aspan=19000000 bada=0 peak=4130 rising=1940"
    t=""
    for ptr,codec in [("01ab","mpeg1video"),("020b","mp2float")]:
        t+=f"0024:trace:dmo:transform_create created transform {ptr} codec={codec}\n"
        for i in range(20):
            t+=f"0068:trace:dmo:transform_push_input transform {ptr} size 1234 pts {i*10000} flags 0x0\n"
    verify(o,t)
    frames="".join(f"QUARTZ_FRAME index={i} id={i} pts={i*400000} end={(i+1)*400000}\n" for i in range(50))
    if not inspect_frames(frames+o.replace('video=49','video=50'),t): raise AssertionError()
    if inspect_frames(frames.split("QUARTZ_FRAME index=49 ")[0]+o,t): raise AssertionError()
    if inspect_frames(frames.replace(' id=34 ',' id=33 ')+o.replace('video=49','video=50'),t): raise AssertionError()
    bad=[(o.replace(a,b),t) for a,b in [("red=25","red=0"),("blue=24","blue=0"),("vad=48","vad=0"),("peak=4130","peak=0"),("rising=1940","rising=12"),("event=1","event=3"),("bada=0","bada=2"),("aspan=19000000","aspan=0"),("audio=75","audio=0")]]
    bad.extend([(o,t.replace("mp2float","aac")),(o,t.replace("transform 01ab size","transform 01ac size")),(o,t.replace("size 1234","size 0")),(o,t+"winegstreamer.dll\n"),(o+"\n"+o,t),(o,""),(o,t.replace("mpeg1video","h264"))])
    for x,y in bad:
        try: verify(x,y)
        except ValueError: continue
        raise AssertionError("false pass")
    print("Verifier: 1 positive /",len(bad),"negative cases passed.")
if __name__=='__main__':
    if sys.argv[1:]==["--self-test"]: selftest()
    elif sys.argv[1:]==["--check-ids"]:
        pixels=sys.stdin.buffer.read()
        check(len(pixels)==50*160*120*3,"pixel_count")
        for k in range(50):
            for i in range(6):
                j=((120*k+60)*160+12+24*i)*3
                rgb=pixels[j:j+3]
                check(min(rgb)>180 if k & (1<<i) else max(rgb)<70,"wrong_source_id")
    elif sys.argv[1:]==["--check-source"]: source_check(json.load(sys.stdin))
    else:
        if not inspect_frames(Path(sys.argv[1]).read_text(errors="replace"), Path(sys.argv[2]).read_text(errors="replace")):
            print("FRAME_SEQUENCE_INCOMPLETE")
            sys.exit(1)
        print("FRAME_SEQUENCE_COMPLETE")
