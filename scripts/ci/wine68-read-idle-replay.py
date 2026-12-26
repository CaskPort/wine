#!/usr/bin/env python3
"""Long non-EOF MPEG2 TS seek discriminator; actual input packets and visible frames."""
import collections,hashlib,json,os,re,subprocess as sp,sys
from decimal import Decimal
from pathlib import Path
import seek as old

FRAMES=384
SIZE=160*120
TARGET_ID=40
FF=["ffmpeg","-nostdin","-v","error","-y","-filter_threads","1","-threads","1"]
def require(ok,msg):
    if not ok:raise ValueError(msg)
def call(args,**kw):
    p=sp.run(args,capture_output=True,timeout=60,**kw)
    if p.returncode:raise RuntimeError(p.stderr.decode(errors="replace")[-1000:])
    return p.stdout
def time90(value):
    value=int(value);return (value*10000000+45000)//90000 if value>=0 else -((-value*10000000+45000)//90000)
def get_ids(data):
    require(len(data)%SIZE==0,"native raw frame boundary")
    result=[]
    for j in range(len(data)//SIZE):
        n=0
        for i in range(9):
            px=data[j*SIZE+60*160+8+16*i]
            require(px<70 or px>180,"ambiguous native identity pixel")
            if px>180:n|=1<<i
        result.append(n)
    return result

def fixture(mode,out):
    require(mode in ("single","multi"),"bad lane")
    raw=b"".join((b"".join(bytes([255 if k&(1<<i) else 0])*16 for i in range(9))+bytes([96])*16)*120 for k in range(FRAMES))
    cmd=FF+["-f","rawvideo","-pix_fmt","gray","-s","160x120","-framerate","25","-i","pipe:0"]
    if mode=="multi":cmd+=["-f","lavfi","-i","sine=frequency=440:sample_rate=44100:duration=15.36"]
    cmd+=["-map","0:v:0","-c:v","mpeg2video","-threads","1","-pix_fmt","yuv420p","-bf","2","-g","10","-sc_threshold","1000000000","-flags","+cgop"]
    if mode=="multi":cmd+=["-map","1:a:0","-c:a","mp2","-ac","1","-b:a","96k"]
    path=Path("seek.ts")
    call(cmd+["-muxdelay","0","-muxpreload","0",str(path)],input=raw)
    streams=json.loads(call(["ffprobe","-v","error","-show_streams","-show_entries","stream=codec_type,codec_name,time_base","-of","json",str(path)]))["streams"]
    require([x["codec_type"] for x in streams]==(["video","audio"] if mode=="multi" else ["video"]),"native stream count")
    require(streams[0]["codec_name"]=="mpeg2video" and streams[0]["time_base"]=="1/90000","native video timebase")
    if mode=="multi":require(streams[1]["codec_name"]=="mp2","native audio codec")
    frames=json.loads(call(["ffprobe","-v","error","-select_streams","v:0","-show_frames","-show_entries","frame=key_frame,best_effort_timestamp,pict_type","-of","json",str(path)]))["frames"]
    pts=[time90(f["best_effort_timestamp"]) for f in frames]
    keys=[i for i,f in enumerate(frames) if f["key_frame"]]
    require(len(pts)==FRAMES and all(b-a==400000 for a,b in zip(pts,pts[1:])),"native frame clock")
    require(keys==list(range(0,FRAMES,10)),"native GOP keys")
    ids=get_ids(call(FF+["-i",str(path),"-map","0:v:0","-pix_fmt","gray","-fps_mode","passthrough","-f","rawvideo","-"]))
    require(ids==list(range(FRAMES)),"native pixel identity")
    packets=json.loads(call(["ffprobe","-v","error","-select_streams","v:0","-show_packets","-show_entries","packet=pts,dts,pos,size,duration,flags","-of","json",str(path)]))["packets"]
    by_pts={int(f["best_effort_timestamp"]):i for i,f in enumerate(frames)}
    values=[dict(id=by_pts[int(x["pts"])],pts90=int(x["pts"]),dts90=int(x["dts"]),
                   pts=time90(x["pts"]),dts=time90(x["dts"]),pos=int(x["pos"]),size=int(x["size"]),key="K" in x["flags"]) for x in packets]
    require(len(values)==FRAMES and sorted(x["id"] for x in values)==list(range(FRAMES)) and
            all(b["pos"]>a["pos"] for a,b in zip(values,values[1:])),"native packet mapping")
    require(next(x for x in values if x["id"]==TARGET_ID)["key"],"target is not native key")
    data=dict(mode=mode,sha256=hashlib.sha256(path.read_bytes()).hexdigest(),pts=pts,keys=keys,target=pts[TARGET_ID],packets=values,streams=streams)
    (out/"fixture.json").write_text(json.dumps(data,indent=2))
    (out/"seek.ts").write_bytes(path.read_bytes())
    return data

def instrument():
    old.instrument()
    p=Path("ds.c");s=p.read_text()
    def edit(a,b):
        nonlocal s
        require(s.count(a)==1,"instrumentation context: "+a[:80]);s=s.replace(a,b)
    edit("static HANDLE old_sample_event;","static HANDLE old_sample_event, old_audio_event;\nstatic BOOL active_multi;")
    edit("    (void)clock;\n    if (!o->video || n<160*120*4",'''    (void)clock;
    if (!o->video) {
        if (n<=0 || n>IMediaSample_GetSize(s) || timing!=S_OK) {
            seek_log("SEEK_INVALID audio length=%ld hr=%08lx\\n",n,(unsigned long)timing);
            return E_FAIL;
        }
        seek_log("SEEK_AUDIO pts=%lld end=%lld size=%ld tid=%lu\\n",t,end,n,(unsigned long)GetCurrentThreadId());
        if(t>=0) SetEvent(old_audio_event);
        return S_OK;
    }
    if (n<160*120*4''')
    edit("for(int i=0;i<6;i++)","for(int i=0;i<9;i++)")
    edit("p+4*(60*160+12+24*i)","p+4*(60*160+8+16*i)")
    edit("if(id>=2 && id<40 && t>=0 && !preroll)","if(id>=2 && id<40 && t>=0 && !preroll)")
    edit("IPin *out=pin(splitter,PINDIR_OUTPUT,NULL), *in=pin(tap,PINDIR_INPUT,NULL);","IPin *out=pin(splitter,PINDIR_OUTPUT,active_multi?&want.majortype:NULL), *in=pin(tap,PINDIR_INPUT,NULL);")
    edit("if(argc!=2 || !MultiByteToWideChar","if(argc!=4 || !MultiByteToWideChar")
    edit("old_sample_event=CreateEventW(NULL,TRUE,FALSE,NULL);","active_multi=!strcmp(argv[3],\"multi\");\n    target=_strtoi64(argv[2],NULL,10);\n    old_audio_event=CreateEventW(NULL,TRUE,FALSE,NULL);\n    old_sample_event=CreateEventW(NULL,TRUE,FALSE,NULL);")
    edit("MUST(old_sample_event);","MUST(old_sample_event && old_audio_event && target>0);")
    edit("IBaseFilter *source=filter(&CLSID_AsyncReader,L\"Source\"), *split=source;\n    IBaseFilter_AddRef(split);","IBaseFilter *source=filter(&CLSID_AsyncReader,L\"Source\"), *split=active_multi?filter(&CLSID_MPEG1Splitter,L\"Splitter\"):source;\n    if(!active_multi) IBaseFilter_AddRef(split);")
    edit("branch(split,&video); if(!automatic) branch(split,&audio);","if(active_multi) wire(source,split,NULL);\n    branch(split,&video); if(active_multi) branch(split,&audio);")
    edit("MUST(WaitForSingleObject(old_sample_event,10000)==WAIT_OBJECT_0);","MUST(WaitForSingleObject(old_sample_event,10000)==WAIT_OBJECT_0);\n    if(active_multi) MUST(WaitForSingleObject(old_audio_event,5000)==WAIT_OBJECT_0);")
    edit("IMediaEvent_WaitForCompletion(events,15000,&code)","IMediaEvent_WaitForCompletion(events,30000,&code)")
    edit("CloseHandle(old_sample_event);CoUninitialize();","CloseHandle(old_sample_event);CloseHandle(old_audio_event);CoUninitialize();")
    p.write_text("#include <string.h>\n"+s)

def one(lines,pattern):
    rows=[(i,m) for i,l in enumerate(lines) if (m:=re.search(pattern,l))]
    require(len(rows)==1,"nonunique marker "+pattern)
    return rows[0]
def map_packet(packets,target,pts,dts,size):
    matches=[p for p in packets if (p["pts"],p["dts"],p["size"])==(pts+target,dts+target,size)]
    require(len(matches)==1,"unattributed compressed packet")
    return matches[0]

def intervals(lines,start,end,kind,demuxer=None):
    # Same-thread start/terminal pairs; order is an observation of trace,
    # not a proof that a missing terminal means native code was still executing.
    open_reads={};pairs=[]
    for i,l in enumerate(lines):
        if kind=="demux":
            m=re.match(r"(\w+):trace:quartz:winedmo_demuxer_read_with_timestamps demuxer (\S+), stream ",l)
            done=re.match(r"(\w+):(?:trace|warn):quartz:winedmo_demuxer_read_with_timestamps (?:Got buffer |Reached end of media file |Failed |Buffer )",l)
        else:
            m=re.match(r"(\w+):trace:quartz:read_callback stream (\S+), size ",l)
            done=re.match(r"(\w+):(?:trace|warn):quartz:read_callback (?:Read |Failed to read )",l)
        if m:
            # Never invent a terminal for an incomplete prior call.
            open_reads[m[1]]=(i,m[2])
        elif done and done[1] in open_reads:
            j,identity=open_reads.pop(done[1]);pairs.append((j,i,identity))
    return [dict(begin=j,end=i) for j,i,identity in pairs if j<start<i and (demuxer is None or identity==demuxer)]

def analyze(text,fixture,mode):
    lines=text.replace("\r","").splitlines();target=fixture["target"]
    req,rm=one(lines,rf"^SEEK_CONTROL request target={target} old_position=(-?\d+) tid=\d+$")
    ret,_=one(lines,rf"^SEEK_CONTROL returned hr=00000000 target={target}$")
    eos,_=one(lines,r"^SEEK_CONTROL completion hr=00000000 event=1$")
    require(0<=int(rm[1])<target and req<ret<eos,"request timing/completion")
    require("SEEK_INVALID" not in text and "winegstreamer.dll" not in text.lower(),"observer/backend failure")
    # Active means no generation-checked native EOF before request; not just
    # visible sample playback. The multi-pin fixture is outside cache by design.
    prior_eof=[i for i,l in enumerate(lines[:req]) if "dmo_demux_thread Demuxer reached end of file" in l]
    require(not prior_eof,"not active: earlier native demux EOF")
    seek=[(i,m[1]) for i,l in enumerate(lines[req:ret],req) if (m:=re.search(r":trace:dmo:demuxer_seek demuxer (\S+), timestamp 0x\w+",l))]
    require(seek,"no actual native seek")
    require(len(set(id for _,id in seek))==1,"different native demuxers")
    # Independently capture every selected cache decision, and native read
    # completion crossing any seek-boundary (not implied by active mode).
    takes=[l.split("MPEG2 EOF index take",1)[1].strip() for l in lines[req:ret] if "MPEG2 EOF index take " in l]
    require(mode=="single","partial-index replay is single-pin only")
    require(len(seek)==1,"unexpected native fallback or additional seek")
    target_packet=next(p for p in fixture["packets"] if p["id"]==TARGET_ID)
    require(len(takes)==1,"missing or repeated first-seek decision")
    decision=re.fullmatch(r"flags (?:0x)?2 valid 1 complete 0 keys ([1-9]\d*) target (-?\d+) last DTS (-?\d+) selected 1\.",takes[0])
    require(decision and int(decision[2])==target_packet["pts90"] and int(decision[3])>=int(decision[2]),
            "no covered read-idle partial index selection")
    byte=[i for i,l in enumerate(lines[req:ret],req) if re.search(
        rf"Read-idle MPEG2 TS indexed byte seek pts {target_packet['pts90']} dts {target_packet['dts90']} pos {target_packet['pos']}$",l)]
    require(len(byte)==1 and seek[0][0]<byte[0]<ret,"no exact read-idle byte-seek receipt")
    def segments(pin):
        regex=rf'sink_NewSegment .* L"{pin}":L"Input", start ([0-9.]+), stop ([0-9.]+), rate ([0-9.e+\-]+)\.'
        vals=[(i,m) for i,l in enumerate(lines[:eos]) if (m:=re.search(regex,l))]
        require(len(vals)==2,"missing old/new segment: "+pin)
        (oldseg,m0),(newseg,m1)=vals
        require(int(Decimal(m0[1])*10000000)==0 and int(Decimal(m1[1])*10000000)==target and
                Decimal(m0[3])==Decimal(m1[3])==1,"wrong segment: "+pin)
        begin=[i for i,l in enumerate(lines[:eos]) if re.search(r'sink_BeginFlush .* L"'+pin+r'":L"Input"',l)]
        end=[i for i,l in enumerate(lines[:eos]) if re.search(r'sink_EndFlush .* L"'+pin+r'":L"Input"',l)]
        require(len(begin)==len(end)==1 and oldseg<req<begin[0]<end[0]<newseg<eos,"flush order: "+pin)
        return oldseg,newseg,begin[0],end[0]
    oldseg,newseg,begin,end=segments("Video tap")
    if mode=="multi":
        audio_old,audio_new,audio_begin,audio_end=segments("Audio tap")
        audio=[i for i,l in enumerate(lines) if l.startswith("SEEK_AUDIO ")]
        require(any(audio_old<i<req for i in audio) and any(audio_new<i<eos for i in audio),"two connected active pins not witnessed")
        require(not any(audio_begin<i<audio_new for i in audio),"audio delivered across flush")
    decoder=re.findall(r":trace:dmo:transform_create created transform (\S+) codec=mpeg2video\s*$",text,re.M)
    require(len(decoder)==1,"mpeg2 decoder identity")
    ident=re.escape(decoder[0])
    pattern=r":trace:quartz:winedmo_transform_push_input transform "+ident+r" data \S+ size (\d+) pts (-?\d+) dts (-?\d+)\s*$"
    pairs=[(i,m) for i,l in enumerate(lines[newseg:eos],newseg) if (m:=re.search(pattern,l))]
    require(pairs,"no compressed input after seek")
    size,pts,dts=map(int,pairs[0][1].groups())
    first=map_packet(fixture["packets"],target,pts,dts,size)
    key=next(p for p in fixture["packets"] if p["id"]==TARGET_ID)
    # The native DMO trace must independently corroborate this packet's key bit.
    flag_match=next((re.search(r":trace:dmo:transform_push_input transform "+ident+r" size "+str(size)+r" pts "+str(pts)+r" flags (0x[0-9a-fA-F]+|[0-9]+)$",l)
                     for l in lines[pairs[0][0]:eos]
                     if re.search(r":trace:dmo:transform_push_input transform "+ident+r" size "+str(size)+r" pts "+str(pts)+r" flags (0x[0-9a-fA-F]+|[0-9]+)$",l)),None)
    require(flag_match and int(flag_match[1],0)&0x100 and bool(int(flag_match[1],0)&1)==first["key"],
            "paired/key-bit disagreement with independent packet map")
    visible=[];oldvisible=[];timestamp_errors=[]
    for i,l in enumerate(lines):
        m=old.SAMPLE.fullmatch(l)
        if not m:continue
        fid,pts,stop,pre,_,_=map(int,m.groups())
        require(0<=fid<FRAMES and stop-pts==400000,"bad visible identity/duration")
        require(not begin<i<newseg,"sample inside flush")
        if oldseg<i<begin and not pre and pts>=0:
            require(pts==fixture["pts"][fid],"old visible PTS mismatch")
            if i<req:oldvisible.append(fid)
        if newseg<i<eos and not pre and pts>=0:
            if pts!=fixture["pts"][fid]-target:timestamp_errors.append(dict(id=fid,pts=pts,expected=fixture["pts"][fid]-target))
            visible.append(fid)
    require(oldvisible==list(range(len(oldvisible))) and len(oldvisible)>=3 and oldvisible[-1]<TARGET_ID,
            "no contiguous independently observed old visible prefix before seek")

    seeks=[]
    for i,l in enumerate(lines[seek[0][0]:newseg],seek[0][0]):
        if (m:=re.search(r":trace:dmo:unix_seek_callback opaque \S+, offset (0x[0-9a-f]+|0), whence 0$",l)):
            seeks.append(int(m[1],0))
    read_overlap=intervals(lines,seek[0][0],end,"demux",seek[0][1])
    callback_overlap=intervals(lines,seek[0][0],end,"callback")
    require(not read_overlap and not callback_overlap,"observed read overlap on read-idle lane")
    # Native read-idle route explicitly promises no read while the private
    # seek is executing. Reject any actual AVIO read invocation in it.
    require(not any(re.search(r":trace:(?:dmo:unix_read_callback|quartz:read_callback) ",l)
                    for l in lines[seek[0][0]:byte[0]+1]),"read callback during indexed seek")
    return dict(mode=mode,active_non_eof=True,native_seek_calls=len(seek),cache_decisions=takes,
                byte_seek_receipt=lines[byte[0]],
                first_native_seek=seek[0][0],native_absolute_seeks=seeks[-16:],
                read_overlap=intervals(lines,seek[0][0],end,"demux",seek[0][1]),
                callback_overlap=intervals(lines,seek[0][0],end,"callback"),
                first_compressed_packet=first,target_key_packet=key,
                first_boundary="PACKET_LANDING" if first["id"]!=TARGET_ID else
                    ("VISIBLE_OUTPUT_OR_LATER" if visible!=list(range(TARGET_ID,FRAMES)) or timestamp_errors else "EXACT_VISIBLE"),
                visible_ids=visible,timestamp_errors=timestamp_errors[:16],pass_exact=not timestamp_errors and visible==list(range(TARGET_ID,FRAMES)) and first["id"]==TARGET_ID)

def runtime(mode):
    require(mode=="single","no multi-pin success claim")
    out=Path("results").resolve();data=fixture(mode,out);rows=[]
    for bits in (32,64):
        row=dict(bits=bits,mode=mode,status="INCOMPLETE");trace=out/f"pe{bits}.trace";stdout=out/f"pe{bits}.stdout"
        try:
            env=dict(os.environ,WINEDEBUG="-all,+quartz,+dmo,+loaddll,+strmbase")
            with stdout.open("wb") as a,trace.open("wb") as b:
                r=sp.run(["timeout","-k","3","55",os.environ["WINELOADER"],f"./ds{bits}.exe","seek.ts",str(data["target"]),mode],
                         env=env,stdout=a,stderr=b,timeout=60)
            row["rc"]=r.returncode;require(trace.stat().st_size<64_000_000,"trace bound");raw=trace.read_bytes()
            row["trace_sha256"]=hashlib.sha256(raw).hexdigest()
            # Preserve evidence even if the test exits or observation is incomplete.
            row.update(analyze(raw.decode(errors="replace"),data,mode))
            row["status"]="PASS" if r.returncode==0 and row["pass_exact"] else "FAIL"
        except Exception as exc:row.update(status="FAIL",reason=str(exc)[:300])
        rows.append(row);(out/"active-matrix.json").write_text(json.dumps(rows,indent=2))
    print("ACTIVE_NON_EOF_MATRIX_OBSERVED",mode,[(r["bits"],r["status"],r.get("first_boundary")) for r in rows])
    require(all(r["status"]=="PASS" for r in rows),"active non-EOF seek remains red or unverified")

if __name__=="__main__":
    if sys.argv[1]=="instrument":instrument()
    elif sys.argv[1]=="fixture":fixture(sys.argv[2],Path("results"))
    else:runtime(sys.argv[2])
