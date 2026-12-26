#!/usr/bin/env python3
"""Independent existing-archive MPEG2/MP2 graph vs direct pin seek observer."""
import hashlib,json,os,re,sys,subprocess as sp
from decimal import Decimal
from pathlib import Path
import active

FIXTURE="189d2eb25b56355cb2d01db815054a03fee43c2e7df7cd1dd773fe00de3dd7dc"
PLANS={"graph":("graph","graph"),"audio":("audio","video"),"video":("video","audio")}
IDS=(40,80)
def instrument():
    active.instrument()
    p=Path("ds.c");s=p.read_text()
    def edit(a,b):
        nonlocal s
        active.require(s.count(a)==1,"observer source boundary "+a[:80]);s=s.replace(a,b)
    edit("static BOOL active_multi;","static BOOL active_multi;\nstatic HANDLE post_video,post_audio;\nstatic LONG post_enabled;")
    edit("        if(t>=0) SetEvent(old_audio_event);","        if(t>=0) { SetEvent(old_audio_event); if(InterlockedCompareExchange(&post_enabled,0,0)) SetEvent(post_audio); }")
    edit("    if(id>=2 && id<40 && t>=0 && !preroll) SetEvent(old_sample_event);","    if(id>=2 && id<40 && t>=0 && !preroll) SetEvent(old_sample_event);\n    if(t>=0 && !preroll && InterlockedCompareExchange(&post_enabled,0,0)) SetEvent(post_video);")
    edit("    active_multi=!strcmp(argv[3],\"multi\");","    active_multi=TRUE;\n    const char *plan=argv[3];\n    MUST(!strcmp(plan,\"graph\")||!strcmp(plan,\"audio\")||!strcmp(plan,\"video\"));")
    edit("    MUST(old_sample_event && old_audio_event && target>0);","    post_video=CreateEventW(NULL,TRUE,FALSE,NULL); post_audio=CreateEventW(NULL,TRUE,FALSE,NULL);\n    MUST(old_sample_event && old_audio_event && post_video && post_audio && target==16400000);")
    edit("    OK(IGraphBuilder_QueryInterface(graph,&IID_IMediaSeeking,(void**)&seeking));","""    OK(IGraphBuilder_QueryInterface(graph,&IID_IMediaSeeking,(void**)&seeking));
    IPin *vp=pin(split,PINDIR_OUTPUT,&MEDIATYPE_Video), *ap=pin(split,PINDIR_OUTPUT,&MEDIATYPE_Audio);
    IMediaSeeking *vs=NULL,*as=NULL;
    MUST(vp!=ap);
    OK(IPin_QueryInterface(vp,&IID_IMediaSeeking,(void**)&vs));
    OK(IPin_QueryInterface(ap,&IID_IMediaSeeking,(void**)&as));
    MUST(vs!=as);
    seek_log("TX_PIN video=%p audio=%p video_seek=%p audio_seek=%p\\n",(void*)vp,(void*)ap,(void*)vs,(void*)as);""")
    a=s.index('    seek_log("SEEK_CONTROL request target=')
    b=s.index('    h=IMediaEvent_WaitForCompletion',a)
    s=s[:a]+'''    for (int j=0;j<2;j++) {
        const char *caller=!strcmp(plan,"graph")?"graph":j==0?plan:!strcmp(plan,"audio")?"video":"audio";
        IMediaSeeking *chosen=!strcmp(caller,"graph")?seeking:!strcmp(caller,"audio")?as:vs;
        LONGLONG c=target+16000000LL*j, ac=-1,vc=-1,returned=c;
        HRESULT ah=IMediaSeeking_GetCurrentPosition(as,&ac), vh=IMediaSeeking_GetCurrentPosition(vs,&vc);
        seek_log("TX_BEFORE step=%d audio_hr=%08lx audio=%lld video_hr=%08lx video=%lld\\n",j+1,(unsigned long)ah,ac,(unsigned long)vh,vc);
        InterlockedExchange(&post_enabled,0); ResetEvent(post_video); ResetEvent(post_audio);
        seek_log("TX_REQUEST step=%d caller=%s target=%lld tid=%lu\\n",j+1,caller,c,(unsigned long)GetCurrentThreadId());
        h=IMediaSeeking_SetPositions(chosen,&returned,AM_SEEKING_AbsolutePositioning|AM_SEEKING_ReturnTime,NULL,AM_SEEKING_NoPositioning);
        seek_log("TX_RETURN step=%d hr=%08lx target=%lld returned=%lld\\n",j+1,(unsigned long)h,c,returned);
        ac=vc=-1;
        ah=IMediaSeeking_GetCurrentPosition(as,&ac); vh=IMediaSeeking_GetCurrentPosition(vs,&vc);
        seek_log("TX_AFTER step=%d audio_hr=%08lx audio=%lld video_hr=%08lx video=%lld\\n",j+1,(unsigned long)ah,ac,(unsigned long)vh,vc);
        if(j==0) {
            HANDLE both[]={post_video,post_audio};
            InterlockedExchange(&post_enabled,1);
            DWORD wait=WaitForMultipleObjects(2,both,TRUE,3500);
            InterlockedExchange(&post_enabled,0);
            seek_log("TX_POST step=1 result=%lu video=%lu audio=%lu\\n",(unsigned long)wait,
                (unsigned long)WaitForSingleObject(post_video,0),(unsigned long)WaitForSingleObject(post_audio,0));
        }
    }
'''+s[b:]
    edit("    IMediaSeeking_Release(seeking);","    IMediaSeeking_Release(vs); IMediaSeeking_Release(as); IPin_Release(vp); IPin_Release(ap);\n    IMediaSeeking_Release(seeking);")
    edit("    CloseHandle(old_sample_event);","    CloseHandle(post_video); CloseHandle(post_audio);\n    CloseHandle(old_sample_event);")
    p.write_text(s)
def ptr(s):return int(s,16)
def time(s):return int(Decimal(s)*10000000)
def trace_events(lines,offset=0):
    out=[]
    for i,l in enumerate(lines,offset):
        if m:=re.search(r"dmo_seeking_SetPositions pin ([0-9a-fA-F]+), current ([0-9.]+), current_flags (\S+), stop (\S+), stop_flags (\S+)\.",l):
            out.append(dict(line=i,kind="pin_call",pin=ptr(m[1]),target=time(m[2]),flags=int(m[3],0)))
        elif m:=re.search(r"DirectShow parser SetPositions seek to ([0-9.]+)\.",l):
            out.append(dict(line=i,kind="parser_target",target=time(m[1])))
        elif m:=re.search(r":trace:dmo:demuxer_seek demuxer (\S+), timestamp (0x[0-9a-f]+|0)",l):
            out.append(dict(line=i,kind="native",demux=m[1],target=int(m[2],0)))
        elif m:=re.search(r"winedmo_demuxer_seek failed, status (0x[0-9a-f]+)",l):
            out.append(dict(line=i,kind="native_failed",status=m[1]))
        elif m:=re.search(r'sink_NewSegment .* L"(Audio|Video) tap":L"Input", start ([0-9.]+), stop ([0-9.]+), rate ([0-9.e+\-]+)\.',l):
            out.append(dict(line=i,kind="segment",pin=m[1].lower(),target=time(m[2]),stop=time(m[3]),rate=float(m[4])))
        elif m:=re.search(r'sink_(BeginFlush|EndFlush) .* L"(Audio|Video) tap":L"Input"',l):
            out.append(dict(line=i,kind=m[1],pin=m[2].lower()))
    return out
def analyze(text,fixture,plan):
    lines=text.replace("\r","").splitlines();rows=[];errors=[]
    def one(pattern):
        found=[(i,m) for i,l in enumerate(lines) if (m:=re.fullmatch(pattern,l))]
        if len(found)!=1:raise ValueError("missing/nonunique "+pattern)
        return found[0]
    def ck(ok,msg):
        if not ok:errors.append(msg)
    _,pins=one(r"TX_PIN video=([0-9A-Fa-fx]+) audio=([0-9A-Fa-fx]+) video_seek=([0-9A-Fa-fx]+) audio_seek=([0-9A-Fa-fx]+)")
    lookup={ptr(pins[1]):"video",ptr(pins[2]):"audio"}
    ck(len(lookup)==2 and ptr(pins[3])!=ptr(pins[4]),"distinct direct interface identities")
    reqs=[one(rf"TX_REQUEST step={j} caller=(\w+) target=(\d+) tid=\d+") for j in (1,2)]
    completions=[i for i,l in enumerate(lines) if re.fullmatch(r"SEEK_CONTROL completion hr=00000000 event=1",l)]
    ck(len(completions)==1,"missing graph completion")
    end=completions[0] if len(completions)==1 else len(lines)
    ck("SEEK_INVALID" not in text and "winegstreamer.dll" not in text.lower(),"invalid observer/backend")
    ck(not any("dmo_demux_thread Demuxer reached end of file" in l for l in lines[:reqs[0][0]]),"not active before first request")
    old=trace_events(lines[:reqs[0][0]])
    ck({x["pin"] for x in old if x["kind"]=="segment" and x["target"]==0}=={"audio","video"},"initial segments")
    ck(any(l.startswith("SEEK_AUDIO ") for l in lines[:reqs[0][0]]) and any(l.startswith("SEEK_SAMPLE ") for l in lines[:reqs[0][0]]),"initial samples")
    for j,((req,rm),caller,fid) in enumerate(zip(reqs,PLANS[plan],IDS),1):
        limit=reqs[j][0] if j==1 else end;target=fixture["pts"][fid]
        ck(rm[1]==caller and int(rm[2])==target,f"step{j} wrong request")
        ret,r=one(rf"TX_RETURN step={j} hr=([0-9a-f]+) target=(\d+) returned=(-?\d+)")
        ai,after=one(rf"TX_AFTER step={j} audio_hr=([0-9a-f]+) audio=(-?\d+) video_hr=([0-9a-f]+) video=(-?\d+)")
        ck(req<ret<ai<limit and r[1]=="00000000" and int(r[2])==int(r[3])==target,f"step{j} HRESULT/ReturnTime")
        ev=trace_events(lines[req:limit],req)
        for e in ev:
            if e["kind"]=="pin_call":e["caller"]=lookup.get(e["pin"],"unknown")
        calls=[e for e in ev if e["kind"]=="pin_call"]
        native=[e for e in ev if e["kind"]=="native"]
        parser=[e for e in ev if e["kind"]=="parser_target"]
        ck(sorted(e["caller"] for e in calls)==(["audio","video"] if caller=="graph" else [caller]) and all(e["target"]==target for e in calls),f"step{j} caller mapping")
        ck(len(native)==len(parser)==1 and native[0]["target"]==parser[0]["target"]==target and req<native[0]["line"]<ret,f"step{j} stale/duplicate native seek")
        ck(not any(e["kind"]=="native_failed" for e in ev),f"step{j} native failure")
        ck(after[1]==after[3]=="00000000" and int(after[2])==int(after[4])==target,f"step{j} stale pin current")
        for pin in ("audio","video"):
            p=[e for e in ev if e.get("pin")==pin]
            seg=[e for e in p if e["kind"]=="segment"]
            flush=[e for e in p if e["kind"] in ("BeginFlush","EndFlush")]
            ck(len(seg)==1 and seg[0]["target"]==target and seg[0]["rate"]==1.0 and len(flush)==2 and [e["kind"] for e in flush]==["BeginFlush","EndFlush"] and flush[1]["line"]<seg[0]["line"],f"step{j} {pin} missing/wrong/duplicate segment or flush")
            if seg:
                sample=[(i,l) for i,l in enumerate(lines[seg[-1]["line"]+1:limit],seg[-1]["line"]+1) if l.startswith("SEEK_AUDIO " if pin=="audio" else "SEEK_SAMPLE ")]
                ck(bool(sample),f"step{j} {pin} no post-segment samples")
        video_seg=[e for e in ev if e["kind"]=="segment" and e["pin"]=="video"]
        visible=[]
        if video_seg:
            for l in lines[video_seg[-1]["line"]+1:limit]:
                if m:=active.old.SAMPLE.fullmatch(l):
                    ident,pts,stop,pre,_,_=map(int,m.groups())
                    if not pre and pts>=0:
                        visible.append(ident);ck(0<=ident<len(fixture["pts"]) and pts==fixture["pts"][ident]-target and stop-pts==400000,f"step{j} visible timestamp {ident}")
        ck(bool(visible) and visible==list(range(fid,fid+len(visible))),f"step{j} visible identity/order")
        if j==2:ck(visible==list(range(fid,active.FRAMES)),f"step{j} incomplete final frames")
        rows.append(dict(step=j,caller=caller,target=target,returned=int(r[3]),hr=r[1],audio_current=int(after[2]),video_current=int(after[4]),events=ev,visible_ids=visible))
    return dict(plan=plan,steps=rows,errors=list(dict.fromkeys(errors)),pass_exact=not errors)
def runtime():
    out=Path("results").resolve();data=active.fixture("multi",out)
    active.require(data["sha256"]==FIXTURE,"fixture differs from authenticated prior run")
    matrix=[]
    for plan in PLANS:
        for bits in (32,64):
            row=dict(plan=plan,bits=bits,status="INCOMPLETE");trace=out/f"{plan}-pe{bits}.trace"
            try:
                env=dict(os.environ,WINEDEBUG="-all,+quartz,+dmo,+loaddll,+strmbase")
                with (out/f"{plan}-pe{bits}.stdout").open("wb") as so,trace.open("wb") as se:
                    r=sp.run(["timeout","-k","3","55",os.environ["WINELOADER"],f"./ds{bits}.exe","seek.ts",str(data["target"]),plan],env=env,stdout=so,stderr=se,timeout=60)
                row["rc"]=r.returncode
                active.require(trace.stat().st_size<64_000_000,"trace bound")
                raw=trace.read_bytes();row["trace_sha256"]=hashlib.sha256(raw).hexdigest()
                row.update(analyze(raw.decode(errors="replace"),data,plan))
                row["status"]="PASS" if r.returncode==0 and row["pass_exact"] else "FAIL"
            except Exception as e:row.update(status="FAIL",reason=str(e)[:300])
            matrix.append(row);(out/"multi-matrix.json").write_text(json.dumps(matrix,indent=2))
    print("MULTI_TRANSACTION_RESULTS",[(r["plan"],r["bits"],r["status"]) for r in matrix])
    active.require(all(r["status"]=="PASS" for r in matrix),"multi transaction contract red/unverified")
if __name__=="__main__":
    if sys.argv[1:]==["instrument"]:instrument()
    elif sys.argv[1:]==["runtime"]:runtime()
    else:raise ValueError("unexpected command")
