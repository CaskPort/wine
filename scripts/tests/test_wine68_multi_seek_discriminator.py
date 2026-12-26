import sys,pathlib,importlib.util
p=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(p.parent))
spec=importlib.util.spec_from_file_location("multi",p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def seg(pin,t):return f'33:trace:quartz:sink_NewSegment pin 0x1 L"{pin} tap":L"Input", start {t}, stop 15.36, rate 1.0.'
def flush(pin,name):return f'11:trace:quartz:sink_{name} pin 0x1 L"{pin} tap":L"Input".'
def video(i,target):return f"SEEK_SAMPLE id={i} pts={400000+400000*i-target} end={800000+400000*i-target} preroll=0 discontinuity=0 tid=3"
def audio():return "SEEK_AUDIO pts=0 end=261224 size=2304 tid=4"
def traces(plan):
    lines=["TX_PIN video=100 audio=200 video_seek=300 audio_seek=400",seg("Audio","0.0"),seg("Video","0.0"),video(0,0),audio()]
    for j,(caller,fid,t) in enumerate(zip(m.PLANS[plan],m.IDS,("1.64","3.24")),1):
        target=400000+fid*400000
        lines += [f"TX_REQUEST step={j} caller={caller} target={target} tid=10"]
        cs=("audio","video") if caller=="graph" else (caller,)
        for name in cs:
            lines.append(f"11:trace:quartz:dmo_seeking_SetPositions pin {'100' if name=='video' else '200'}, current {t}, current_flags 0x9, stop 0.0, stop_flags 0.")
        lines += [flush("Audio","BeginFlush"),flush("Video","BeginFlush"),
              f"11:warn:quartz:dmo_seeking_SetPositions DirectShow parser SetPositions seek to {t}.",
              f"11:trace:dmo:demuxer_seek demuxer 1000, timestamp {target:#x}",
              flush("Audio","EndFlush"),flush("Video","EndFlush"),
              f"TX_RETURN step={j} hr=00000000 target={target} returned={target}",
              f"TX_AFTER step={j} audio_hr=00000000 audio={target} video_hr=00000000 video={target}",seg("Audio",t),seg("Video",t),audio()]
        lines += [video(i,target) for i in range(fid,384 if j==2 else fid+3)]
    return "\n".join(lines+["SEEK_CONTROL completion hr=00000000 event=1"])
fixture={"pts":[400000+400000*i for i in range(384)]}
for plan in m.PLANS:
    a=m.analyze(traces(plan),fixture,plan);assert a["pass_exact"],a["errors"]
s=traces("audio")
for old,new in (
    ("pin 200, current 1.64","pin 100, current 1.64"),
    ("DirectShow parser SetPositions seek to 1.64","DirectShow parser SetPositions seek to 0.0"),
    ("timestamp 0xfa3e80","timestamp 0"),
    ("timestamp 0xfa3e80","timestamp 0xfa3e80\n11:trace:dmo:demuxer_seek demuxer 1000, timestamp 0xfa3e80"),
    ("timestamp 0xfa3e80","timestamp 0xfa3e80\n11:warn:quartz:dmo_seeking_SetPositions winedmo_demuxer_seek failed, status 0xc0000001."),
    ("video_hr=00000000 video=16400000","video_hr=00000000 video=0"),
    ("returned=16400000","returned=0"),
    (seg("Video","1.64"),seg("Video","0.0")),
    (seg("Video","1.64"),""),
    (flush("Audio","EndFlush"),""),
    ("SEEK_SAMPLE id=40 pts=0","SEEK_SAMPLE id=41 pts=0"),
    ("SEEK_CONTROL completion hr=00000000 event=1","SEEK_CONTROL completion hr=00000000 event=2")):
    assert old in s,old
    assert not m.analyze(s.replace(old,new,1),fixture,"audio")["pass_exact"],old
print("15 multi transaction controls PASS: three caller orders and twelve targeted negatives")
