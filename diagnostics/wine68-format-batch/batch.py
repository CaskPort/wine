"""Pinned #68 synthetic playback matrix. Run from the disposable work directory."""
import array, collections, ctypes as c, hashlib, json, math, os, re, shutil
import subprocess as sp
import sys, time
from pathlib import Path
from verify import inspect_frames, verify

# Encoder, decoder/codec ID, mux/container extension. Every pair gets two tails.
video = {
    "mpeg1video": ("mpeg1video","mpg"), "mpeg2video": ("mpeg2video","mpg ts"),
    "mpeg4": ("mpeg4","avi mp4"), "msmpeg4v2": ("msmpeg4v2","avi"),
    "msmpeg4v3": ("msmpeg4","avi"), "wmv1": ("wmv1","asf"), "wmv2": ("wmv2","asf"),
    "wmv3": (None,"asf"), "vc1": (None,"asf"), "h264": ("libx264","mp4 mkv ts mov"),
    "hevc": ("libx265","mp4 mkv"), "vp8": ("libvpx","webm"),
    "vp9": ("libvpx-vp9","webm mkv"), "av1": ("libaom-av1","webm mp4"),
    "mjpeg": ("mjpeg","avi"), "rawvideo": ("rawvideo","avi"),
    "ffv1": ("ffv1","mkv"), "theora": ("libtheora","ogv"), "h263": ("h263p","avi")
}
audio = {
    "pcm_s16le":("pcm_s16le","wav"),"pcm_f32le":("pcm_f32le","wav"),
    "pcm_alaw":("pcm_alaw","wav"),"pcm_mulaw":("pcm_mulaw","wav"),
    "mp2":("mp2","mp2"),"mp3":("libmp3lame","mp3"),"aac":("aac","m4a aac"),
    "wmav1":("wmav1","asf"),"wmav2":("wmav2","asf"),"wmapro":(None,"asf"),
    "wmalossless":(None,"asf"),"wmavoice":(None,"asf"),"vorbis":("libvorbis","ogg"),
    "opus":("libopus","ogg"),"ac3":("ac3","ac3"),"flac":("flac","flac"),
    "adpcm_ms":("adpcm_ms","wav"),"adpcm_ima_wav":("adpcm_ima_wav","wav")
}
out=Path("results").resolve()
out.mkdir(exist_ok=True)
dry=sys.argv[1:]==["--fixtures"]
start=time.monotonic()
ff=["ffmpeg","-y","-nostdin","-loglevel","error","-filter_threads","1","-threads","1"]
def check(ok,msg):
    if not ok: raise ValueError(msg)
def call(cmd,**kwargs):
    p=sp.run(cmd,stdout=sp.PIPE,stderr=sp.PIPE,timeout=30,**kwargs)
    check(p.returncode==0,p.stderr[-350:].decode(errors="replace"))
    return p.stdout

def inventory():
    for key in ("version","decoders","encoders","demuxers","muxers","protocols","filters"):
        data=call(["ffmpeg","-hide_banner","-"+key])
        (out/(key+".txt")).write_bytes(data)
    lib=c.CDLL("libavcodec.so.60" if not dry else __import__("ctypes.util").util.find_library("avcodec"))
    fmt=c.CDLL("libavformat.so.60" if not dry else __import__("ctypes.util").util.find_library("avformat"))
    class Codec(c.Structure):
        _fields_=[("name",c.c_char_p),("long_name",c.c_char_p),("type",c.c_int),("id",c.c_int)]
    lib.av_codec_iterate.restype=c.POINTER(Codec)
    lib.avcodec_get_name.restype=c.c_char_p
    fmt.avformat_get_riff_video_tags.restype=c.c_void_p
    tags=(c.c_void_p*2)(fmt.avformat_get_riff_video_tags(),None)
    fmt.av_codec_get_tag.restype=c.c_uint
    opaque=c.c_void_p()
    entries=[]
    while True:
        ptr=lib.av_codec_iterate(c.byref(opaque))
        if not ptr: break
        if not lib.av_codec_is_decoder(ptr): continue
        codec=ptr.contents
        name=lib.avcodec_get_name(codec.id).decode()
        tag=fmt.av_codec_get_tag(tags,codec.id) if codec.type==0 else 0
        entries.append(dict(decoder=codec.name.decode(),codec=name,media_type=codec.type,
                            riff_tag=hex(tag),coverage="matrix" if name in video or name in audio
                            else "NOT_RUN: no synthetic route"))
    check(entries and any(x["codec"]=="mpeg1video" for x in entries),"decoder inventory")
    (out/"decoders.json").write_text(json.dumps(entries,indent=1))
    return set(re.findall(r"^ [AVS][^ ]{5}\s+(\S+)",(out/"encoders.txt").read_text(),re.M))

def tones(b):
    return [400,600,800,1000,1200,1600 if b else 1400]
def tone_check(data,b):
    pcm=array.array("h",data)
    check(52000<=len(pcm)<=62000,"PCM duration")
    for i,hz in enumerate(tones(b)):
        w=pcm[9600*i+2800:9600*i+6800]
        check(len(w)==4000 and max(w)>500,"missing tone")
        def energy(f):
            x=2*math.pi*f/48000
            return abs(sum(v*complex(math.cos(j*x),math.sin(j*x)) for j,v in enumerate(w)))
        check(energy(hz)>3*max(energy(f) for f in range(400,1601,200) if f!=hz),("tone",i,hz))
def ids(codec,b):
    n=50 if codec=="mpeg1video" else 12
    return list(range(n-1))+([63] if b else [n-1])
def generate(kind,codec,enc,ext,b):
    f="sample"+str(b)+"."+ext
    if kind=="audio":
        raw=array.array("h",(int(8000*math.sin(2*math.pi*h*i/48000))
                   for h in tones(b) for i in range(9600)))
        call(ff+["-f","s16le","-ar","48000","-ac","1","-i","pipe:0","-c:a",enc,f],input=raw.tobytes())
        tone_check(call(ff+["-i",f,"-f","s16le","-ac","1","-ar","48000","-"]),b)
    else:
        seq=ids(codec,b)
        if codec=="mpeg1video":
            script=Path("mkclip.sh").read_text().split("ffprobe")[0]
            if b: script=script.replace("bitand(n,","bitand(if(eq(n,49),63,n),")
            call(["bash","-c",script])
            os.replace("fixture.mpg",f)
            if not b and not dry:
                check(hashlib.sha256(Path(f).read_bytes()).hexdigest()==
                    "d4f9ce14131923600f5762f1d1b0e3c5c09c3250dd276980c59e5fa0a41d4dab","fixture hash")
        else:
            raw=b"".join((b"".join(bytes([255 if k&(1<<i) else 0])*24 for i in range(6))
                            +bytes([96])*16)*120 for k in seq)
            opts={"libx265":["-x265-params","pools=1:frame-threads=1"],
                  "libaom-av1":["-cpu-used","8"],"mpeg2video":["-bf","2"]}.get(enc,[])
            pix={"mjpeg":"yuvj420p","rawvideo":"bgr24"}.get(enc,"yuv420p")
            call(ff+["-f","rawvideo","-pix_fmt","gray","-s","160x120","-framerate","25",
                     "-i","pipe:0","-c:v",enc,"-threads","1","-pix_fmt",pix]+opts+[f],input=raw)
        raw=call(ff+["-i",f,"-map","0:v","-pix_fmt","gray","-fps_mode","passthrough","-f","rawvideo","-"])
        check(len(raw)==len(seq)*19200,"host count")
        for j,k in enumerate(seq):
            for i in range(6):
                v=raw[j*19200+60*160+12+24*i]
                check(v>180 if k&(1<<i) else v<70,("host ID",j,i,v))
    probe=json.loads(call(["ffprobe","-v","error","-show_entries",
        "stream=codec_name,codec_type:format=format_name","-of","json",f]))
    check(any(s["codec_type"]==kind and s["codec_name"]==codec for s in probe["streams"]),probe)
    meta=dict(probe=probe,sha256=hashlib.sha256(Path(f).read_bytes()).hexdigest())
    if kind=="video":
        frames=json.loads(call(["ffprobe","-v","error","-select_streams","v:0","-show_frames",
            "-show_entries","frame=best_effort_timestamp_time,pict_type","-of","json",f]))["frames"]
        meta["pictures"]="".join(x["pict_type"] for x in frames)
        if codec=="mpeg2video" and ext=="ts":
            check("B" in meta["pictures"],"no actual B frames")
        meta["source_pts"]=[round(float(x["best_effort_timestamp_time"])*10000000)
                           if "best_effort_timestamp_time" in x else None for x in frames]
        check(len(frames)==len(seq) and meta["source_pts"][0]!=None,"host timeline")
    return f,meta

def check_exact_mpeg2_pts(row, stdout):
    frames = [tuple(map(int,m)) for m in re.findall(
        r"^QUARTZ_FRAME index=(\d+) id=(\d+) pts=(-?\d+) end=(-?\d+)$",stdout,re.M)]
    ids = list(range(11)) + [63 if row["tail"] else 11]
    if [(i,k) for i,k,_,_ in frames] != list(enumerate(ids)):
        raise ValueError("frame IDs or order")
    source = row["source_pts"]
    if len(source)!=12 or any(type(p) is not int for p in source):
        raise ValueError("source PTS witness incomplete")
    # Compare the exact archive fixtures opened at their default start, not a
    # general API rule for random files, seek segments or missing timestamps.
    got = [p for _,_,p,_ in frames]
    wrong = [(i,p,e) for i,(p,e) in enumerate(zip(got,source)) if p!=e]
    if wrong:
        raise ValueError(f"absolute PTS index/actual/expected: {wrong}")
    if [(end-pts) for _,_,pts,end in frames] != [400000]*12:
        raise ValueError("fixture sample durations")
    lines=re.findall(r"^QUARTZ_OBS.*$",stdout,re.M)
    if len(lines)!=1 or not re.match(r"QUARTZ_OBS event=1 video=12 .*\bbadv=0\b",lines[0]):
        raise ValueError("missing DS completion")

def validate(row,stdout,trace):
    codec,b=row["codec"],row["tail"]
    ds=row["api"]=="DS"
    check("winegstreamer.dll" not in trace.lower(),"foreign backend")
    if ds:
        obs=[l for l in stdout.splitlines() if l.startswith("QUARTZ_OBS ")]
        check(len(obs)==1 and "event=1 " in obs[0] and " badv=0 " in obs[0],"DS completion")
        if codec=="mpeg1video":
            from terminal import verify_terminal
            import contextlib,io
            with contextlib.redirect_stdout(io.StringIO()):
                verify(obs[0],trace)
                if not b:
                    check(inspect_frames(stdout,trace),"legacy control")
                    verify_terminal(stdout,trace)
            check(re.findall(r"feed_mpeg1_decoder transform \S+ MPEG-1 (.*)",trace)==[
                "parser EOF size "+str(row["last_bytes"]),
                "packet accepted size "+str(row["last_bytes"])+" pts 24600000 dts 24600000",
                "parser EOF size 0","decoder drain accepted"],"parser order")
        items=re.findall(r"^QUARTZ_FRAME index=(\d+) id=(\d+) pts=(-?\d+) end=(-?\d+)$",stdout,re.M)
        check(len(items)==int(re.search(r"video=(\d+)",obs[0])[1]),"DS count")
        check(all(int(z)>int(t) for _,_,t,z in items),"duration")
    else:
        items=re.findall(r"^FRAME (\d+) (\d+) (-?\d+)$",stdout,re.M)
        if row["kind"]=="audio":
            items=re.findall(r"^AUDIO (-?\d+) (\d+)$",stdout,re.M)
            tone_check(Path("decoded.pcm").read_bytes(),b)
            pts=[int(x[0]) for x in items]
            check(all(a<=z for a,z in zip(pts,pts[1:])) and len(set(pts))>1,"audio pts")
        check(items and stdout.strip().splitlines()[-1]=="EOS "+str(len(items)),"MF EOS")
    if row["kind"]=="video":
        seq=ids(codec,b)
        check([(int(x[0]),int(x[1])) for x in items]==list(enumerate(seq)),"ID/order")
        if ds and codec=="mpeg2video":
            check_exact_mpeg2_pts(row,stdout)
            phases=re.findall(r"feed_mpeg1_decoder transform (\S+) MPEG-2 (.*)",trace)
            work=collections.defaultdict(list)
            for identity,event in phases: work[identity].append(event)
            def drained(events):
                empty=[i for i,v in enumerate(events) if v=="parser EOF size 0"]
                end=[i for i,v in enumerate(events) if v=="decoder drain accepted"]
                return (len(empty)==len(end)==1 and empty[0]<end[0]
                        and any(v.startswith("packet accepted size ") for v in events[:empty[0]]))
            check(sum(map(drained,work.values()))==1,"MPEG-2 drain trace")
            return
        pts=[int(x[2]) for x in items]
        check(all(z>a for a,z in zip(pts,pts[1:])),"video pts")
        ref=row["source_pts"]
        check(len(pts)==len(ref) and all(abs(t-pts[0]-(s-ref[0] if s is not None else i*400000))<=10000
            for i,(t,s) in enumerate(zip(pts,ref))),"normalized display PTS")
        if ds and codec=="mpeg1video":
            check(pts==[5000000+i*400000 for i in range(50)],"MPEG1 timestamps")

def paired_input_witness(trace):
    # The Unix transform identity is independent from the PE-side IMediaSample.
    # Match the created MPEG-2 decoder and the actual flag on its Unix input.
    creators = set(re.findall(r"created transform (\S+) codec=mpeg2video\s*$", trace, re.M))
    pushes = []
    for identity, size, pts, flags in re.findall(
            r"transform_push_input transform (\S+) size (\d+) pts (-?\d+) flags (0x[0-9a-fA-F]+|[0-9]+)\s*$",
            trace, re.M):
        if identity in creators and int(flags, 0) & 0x100:
            pushes.append((identity, int(size), int(pts), int(flags, 0)))
    return pushes

def run(row,f):
    ds=row["api"]=="DS"
    target=row["codec"]=="mpeg1video" and ds
    if target: shutil.copyfile(f,"fixture.mpg")
    Path("decoded.pcm").unlink(missing_ok=True)
    args=[] if target else ([f] if ds else [row["kind"],f])
    exe=row["api"].lower()+str(row["bits"])+".exe"
    probe=f'{row["api"]}/{row["bits"]}/{row["codec"]}/{row["ext"]}/{row["tail"]}'
    with (out/"probes.tsv").open("a") as log:
        print(probe,"attempt",sep="\t",file=log)
    p=sp.run(["timeout","-k","2","14",os.environ["WINELOADER"],"./"+exe,*args],
             capture_output=True,timeout=20)
    with (out/"probes.tsv").open("a") as log:
        print(probe,"exit",p.returncode,sep="\t",file=log)
    stdout=p.stdout.decode(errors="replace").replace("\r","")
    trace=p.stderr.decode(errors="replace").replace("\r","")
    row.update(rc=p.returncode,observed=stdout[:6000],
        witness=[s[:240] for s in trace.splitlines() if re.search(
            r"created transform|feed_mpeg1_decoder|transform_drain |(winedmo|quartz|mfreadwrite|winegstreamer)\.dll",s,re.I)][:30])
    if p.returncode==77 and stdout.startswith("UNSUPPORTED ") and not target:
        row.update(status="UNSUPPORTED",reason=stdout.strip())
        return
    check(p.returncode==0,"probe exit "+str(p.returncode))
    check(("quartz.dll" if ds else "mfreadwrite.dll") in trace.lower(),"API not loaded")
    row["transforms"]=re.findall(r"created transform [^ ]+ codec=(\w+)",trace)
    aliases={"av1":{"libdav1d","libaom-av1"},"mp3":{"mp3float"},"mp2":{"mp2float"},
             "opus":{"libopus"},"vorbis":{"libvorbis"},"msmpeg4v3":{"msmpeg4"}}
    names=aliases.get(row["codec"],set())|{row["codec"]}
    row["backend"]=("winedmo transform" if names.intersection(row["transforms"])
                    and "winedmo.dll" in trace.lower() else "API only, decoder unattributed")
    if ds and row["codec"] == "mpeg2video":
        tagged = paired_input_witness(trace)
        row["paired_input_count"] = len(tagged)
        row["paired_inputs"] = tagged[:64]
        row["paired_packet_trace"] = [line[:240] for line in trace.splitlines()
            if re.search(r"feed_mpeg1_decoder transform \S+ MPEG-2 packet accepted size ", line)][:64]
        check(bool(tagged), "MPEG-2 explicit paired timestamp input not witnessed")
    validate(row,stdout,trace)
    row["status"]="PASS"

def save():
    counts=dict(collections.Counter(r["status"] for r in rows))
    path=out/"matrix.json"
    path.with_suffix(".tmp").write_text(json.dumps(rows,indent=1))
    path.with_suffix(".tmp").replace(path)
    table=["|API|PE|codec|extension|A|B|","|---|---|---|---|---|---|"]
    summary={}
    for r in rows:
        key=(r["api"],str(r["bits"]),r["codec"],r["ext"])
        summary.setdefault(key,[]).append(r["status"])
    table.extend("|"+"|".join([*k,*v])+"|" for k,v in summary.items())
    (out/"summary.md").write_text("### Wine #68 synthetic media matrix\n\n"+str(counts)+
        "\n\nSee matrix.json for source hashes, HRESULTs, EOF, IDs and timestamps. "
        "Decoder enumeration alone is not a playback result.\n\n"+"\n".join(table)+"\n")
    return counts


EXPECTED = {('mpeg1video', 'mpg', 0): 'd4f9ce14131923600f5762f1d1b0e3c5c09c3250dd276980c59e5fa0a41d4dab', ('mpeg1video', 'mpg', 1): '01159f2ddfe4c6b5ffa90ed619ddb90db52fff1a2dfabdb766a7495043f24e98', ('mpeg2video', 'mpg', 0): '0f72900f0018a5e3be9c19720075399361baa007eb90d2dbf2b258e80682971d', ('mpeg2video', 'mpg', 1): '5e1eed28dc563e9df2ccc2d005e1efc473b44926da8c1f630a87f6f2dff92e64', ('mpeg2video', 'ts', 0): '7ccb260d0167ab36265a38370acfd65755cb3726e46b06a3b70dcbbc23e46c0d', ('mpeg2video', 'ts', 1): '5f952fc351035e824700bf112789a3dad869faaaec97e21b93619ec6ecae5d58', ('h264', 'mp4', 0): '4710d5ae7f044b948a7920dd92ec1a2f5ad58c95f81174aa34959feefcb69330', ('h264', 'mp4', 1): 'ce38d61e375e72cef4bd49b0c1253771c7c47a392d66d0111752240541e89189', ('h264', 'ts', 0): 'e4ec64ae198981248f0f67db5d383d794d89697f54414f30d8acc9e3c8c5fec0', ('h264', 'ts', 1): '3641f6e35fd2f02bc490bd69ad2135991c2d09f268697d05ad71f1e3de515e94', ('h264', 'mov', 0): 'daa65983a92e0a99a959da3701038c08bf30b182beccd80bf4019813ff38679d', ('h264', 'mov', 1): '5829b56a3c9d82edbe07c58af08cccf81e020b88a2fd42c6b2a7a0d7186833dd'}
def wanted(api,c,x):
    return ((api=="DS" and c in {"mpeg1video","mpeg2video"})
            or (api=="MF" and c=="h264"))
if __name__=="__main__":
    rows=[dict(kind="video",codec=c,encoder=video[c][0],ext=x,api=a,bits=n,
               tail=b,status="NOT_RUN",reason="pending")
          for c,x,b in EXPECTED for a in ("DS","MF") if wanted(a,c,x) for n in (32,64)]
    check(len(rows)==24,"exact row contract")
    save()
    encoders=inventory()
    for (c,x,b),expected in EXPECTED.items():
        group=[r for r in rows if (r["codec"],r["ext"],r["tail"])==(c,x,b)]
        try:
            e=video[c][0]
            check(e in encoders,"required encoder unavailable")
            f,meta=generate("video",c,e,x,b)
            check(meta["sha256"]==expected,"historical fixture bytes changed")
            if c=="mpeg1video":
                sizes=call(["ffprobe","-v","error","-select_streams","v","-show_entries",
                            "packet=size","-of","csv=p=0",f]).splitlines()
                meta["last_bytes"]=int(sizes[-1].split(b",")[0])
        except Exception as ex:
            for r in group: r.update(status="FAIL",reason="fixture: "+str(ex)[:400])
            save()
            continue
        for r in group:
            r.update(meta,reason="fixtures only" if dry else "")
            if not dry:
                try:
                    run(r,f)
                    check(r["status"]=="PASS" and r["backend"]=="winedmo transform",
                          "target decoder not observed")
                except Exception as ex: r.update(status="FAIL",reason=str(ex)[:400])
            print(c,x,b,r["api"],r["bits"],r["status"],r["reason"],flush=True)
            save()
    if dry:
        check(all(r["reason"]=="fixtures only" for r in rows),"fixtures-only failure")
    else:
        check(all(r["status"]=="PASS" for r in rows),"targeted media rows failed")
        print("BATCH_GATE_PASS")
