"""An active DirectShow MPEG2 TS seek, with independent host/native oracle."""
import hashlib,json,os,re,subprocess as sp,sys
from decimal import Decimal
from pathlib import Path
EXPECTED_PTS=[400000+400000*i for i in range(60)]
TARGET=EXPECTED_PTS[40]
EXPECTED_KEYS=list(range(0,60,10))
FF=["ffmpeg","-nostdin","-v","error","-y","-filter_threads","1","-threads","1"]

def call(args,**kwargs):
    p=sp.run(args,capture_output=True,timeout=30,**kwargs)
    if p.returncode: raise RuntimeError(p.stderr.decode(errors="replace")[-1500:])
    return p.stdout

def get_ids(raw):
    assert len(raw)%19200==0
    ids=[]
    for j in range(len(raw)//19200):
        v=0
        for i in range(6):
            pixel=raw[j*19200+60*160+12+24*i]
            assert pixel>180 or pixel<70,(j,i,pixel)
            if pixel>180:v|=1<<i
        ids.append(v)
    return ids

def fixture(out):
    record={"status":"INCOMPLETE","target":TARGET}
    file=out/"fixture.json"
    file.write_text(json.dumps(record,indent=2))
    try:
        raw=b"".join((b"".join(bytes([255 if k&(1<<i) else 0])*24 for i in range(6))+bytes([96])*16)*120 for k in range(60))
        path=Path("seek.ts")
        call(FF+["-f","rawvideo","-pix_fmt","gray","-s","160x120","-framerate","25","-i","pipe:0",
                 "-c:v","mpeg2video","-threads","1","-pix_fmt","yuv420p","-bf","2","-g","10","-sc_threshold","1000000000",
                 "-flags","+cgop","-muxdelay","0","-muxpreload","0",str(path)],input=raw)
        frames=json.loads(call(["ffprobe","-v","error","-select_streams","v:0","-show_frames",
            "-show_entries","frame=key_frame,best_effort_timestamp_time,pict_type","-of","json",str(path)]))["frames"]
        pts=[int(Decimal(f["best_effort_timestamp_time"])*10000000) for f in frames]
        keys=[i for i,f in enumerate(frames) if f["key_frame"]]
        pictures="".join(f["pict_type"] for f in frames)
        decode=["-pix_fmt","gray","-fps_mode","passthrough","-f","rawvideo","-"]
        all_ids=get_ids(call(FF+["-i",str(path)]+decode))
        seek_abs=get_ids(call(FF+["-seek_timestamp","1","-ss","1.64","-i",str(path)]+decode))
        seek_relative=get_ids(call(FF+["-ss","1.64","-i",str(path)]+decode))
        record.update(source_pts=pts,keyframes=keys,pictures=pictures,full_ids=all_ids,absolute_ids=seek_abs,
                      relative_negative_ids=seek_relative,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        (out/"seek.ts").write_bytes(path.read_bytes())
        assert pts==EXPECTED_PTS and keys==EXPECTED_KEYS and pictures.count("B")==36
        assert all_ids==list(range(60)) and seek_abs==list(range(40,60)) and seek_relative==list(range(41,60))
        record["status"]="FIXTURE_VERIFIED"
        file.write_text(json.dumps(record,indent=2))
    except BaseException as exc:
        record.update(status="FIXTURE_FAILED",error=repr(exc))
        file.write_text(json.dumps(record,indent=2));raise

def instrument():
    path=Path("ds.c")
    original=path.read_text()
    start=original.index("static HRESULT WINAPI sample(")
    end=original.index("static const ObserverOps ops=",start)
    pre="#include <stdarg.h>\n"+original[:start]
    sample=r'''static HANDLE old_sample_event;
static void seek_log(const char *format, ...) {
    char line[512];
    DWORD written=0;
    va_list args;
    va_start(args,format);
    int n=vsnprintf(line,sizeof(line),format,args);
    va_end(args);
    if(n<0 || n>=(int)sizeof(line) ||
       !WriteFile(GetStdHandle(STD_ERROR_HANDLE),line,(DWORD)n,&written,NULL) ||
       written!=(DWORD)n) ExitProcess(3);
}
static HRESULT WINAPI sample(Observer *o, double clock, IMediaSample *s) {
    REFERENCE_TIME t=0, end=0;
    BYTE *p=NULL;
    LONG n=IMediaSample_GetActualDataLength(s);
    HRESULT timing=IMediaSample_GetTime(s,&t,&end);
    int id=0, preroll=IMediaSample_IsPreroll(s)==S_OK,
        discontinuity=IMediaSample_IsDiscontinuity(s)==S_OK;
    (void)clock;
    if (!o->video || n<160*120*4 || n>IMediaSample_GetSize(s) ||
        FAILED(IMediaSample_GetPointer(s,&p)) || !p || timing!=S_OK) {
        seek_log("SEEK_INVALID sample length=%ld hr=%08lx\n",n,(unsigned long)timing);
        return E_FAIL;
    }
    for(int i=0;i<6;i++) {
        BYTE *pixel=p+4*(60*160+12+24*i);
        if(pixel[0]>180 && pixel[1]>180 && pixel[2]>180) id|=1<<i;
        else if(pixel[0]>70 || pixel[1]>70 || pixel[2]>70) {
            seek_log("SEEK_INVALID ID pixel\n");return E_FAIL;
        }
    }
    seek_log("SEEK_SAMPLE id=%d pts=%lld end=%lld preroll=%d discontinuity=%d tid=%lu\n",
        id,t,end,preroll,discontinuity,(unsigned long)GetCurrentThreadId());
    if(id>=2 && id<40 && t>=0 && !preroll) SetEvent(old_sample_event);
    return S_OK;
}
'''
    main=original.index("int main(int argc, char **argv) {",end)
    body=original[end:main]
    # Keep existing graph construction/observer negotiation, replace only sample and control flow.
    newmain=r'''int main(int argc, char **argv) {
    automatic=TRUE;
    WCHAR filename[MAX_PATH], path[MAX_PATH];
    IMediaControl *ctrl=NULL;
    IMediaEvent *events=NULL;
    IMediaSeeking *seeking=NULL;
    IFileSourceFilter *loader=NULL;
    LONGLONG target=16400000, duration=0, before=0;
    LONG code=0;
    DWORD caps=0;
    double rate=0;
    OAFilterState state=State_Stopped;
    setvbuf(stdout,NULL,_IONBF,0);
    setvbuf(stderr,NULL,_IONBF,0);
    if(argc!=2 || !MultiByteToWideChar(CP_UTF8,0,argv[1],-1,filename,MAX_PATH)) return 2;
    old_sample_event=CreateEventW(NULL,TRUE,FALSE,NULL);
    MUST(old_sample_event);
    OK(CoInitializeEx(NULL,COINIT_MULTITHREADED));
    OK(CoCreateInstance(&CLSID_FilterGraph,NULL,CLSCTX_INPROC_SERVER,&IID_IGraphBuilder,(void**)&graph));
    IBaseFilter *source=filter(&CLSID_AsyncReader,L"Source"), *split=source;
    IBaseFilter_AddRef(split);
    OK(IBaseFilter_QueryInterface(source,&IID_IFileSourceFilter,(void**)&loader));
    DWORD chars=GetFullPathNameW(filename,MAX_PATH,path,NULL);
    MUST(chars && chars<MAX_PATH);
    OK(IFileSourceFilter_Load(loader,path,NULL)); IFileSourceFilter_Release(loader);
    branch(split,&video); if(!automatic) branch(split,&audio);
    OK(IGraphBuilder_QueryInterface(graph,&IID_IMediaControl,(void**)&ctrl));
    OK(IGraphBuilder_QueryInterface(graph,&IID_IMediaEvent,(void**)&events));
    OK(IGraphBuilder_QueryInterface(graph,&IID_IMediaSeeking,(void**)&seeking));
    HRESULT h=IMediaSeeking_GetCapabilities(seeking,&caps);
    HRESULT f=IMediaSeeking_IsFormatSupported(seeking,&TIME_FORMAT_MEDIA_TIME);
    if(h!=S_OK || f!=S_OK || !(caps&AM_SEEKING_CanSeekAbsolute)) {
        seek_log("SEEK_UNSUPPORTED caps=%08lx hr=%08lx format=%08lx\n",
             (unsigned long)caps,(unsigned long)h,(unsigned long)f);return 77;
    }
    OK(IMediaSeeking_SetTimeFormat(seeking,&TIME_FORMAT_MEDIA_TIME));
    OK(IMediaSeeking_GetDuration(seeking,&duration));
    OK(IMediaSeeking_GetRate(seeking,&rate));
    MUST(duration>target && rate==1.0);
    seek_log("SEEK_CONTROL configured duration=%lld target=%lld\n",duration,target);
    OK(IMediaControl_Run(ctrl));
    MUST(WaitForSingleObject(old_sample_event,10000)==WAIT_OBJECT_0);
    OK(IMediaControl_GetState(ctrl,2000,&state));
    MUST(state==State_Running);
    OK(IMediaSeeking_GetCurrentPosition(seeking,&before));
    LONG_PTR e1,e2; LONG event;
    while(IMediaEvent_GetEvent(events,&event,&e1,&e2,0)==S_OK) {
        IMediaEvent_FreeEventParams(events,event,e1,e2);
        if(event==EC_COMPLETE || event==EC_ERRORABORT) {
            seek_log("SEEK_CONTROL old_graph_completed event=%ld\n",event);
            return 78;
        }
    }
    seek_log("SEEK_CONTROL request target=%lld old_position=%lld tid=%lu\n",
        target,before,(unsigned long)GetCurrentThreadId());
    h=IMediaSeeking_SetPositions(seeking,&target,AM_SEEKING_AbsolutePositioning,NULL,AM_SEEKING_NoPositioning);
    seek_log("SEEK_CONTROL returned hr=%08lx target=%lld\n",(unsigned long)h,target);
    MUST(h==S_OK);
    h=IMediaEvent_WaitForCompletion(events,15000,&code);
    seek_log("SEEK_CONTROL completion hr=%08lx event=%ld\n",(unsigned long)h,code);
    MUST(h==S_OK && code==EC_COMPLETE);
    OK(IMediaControl_Stop(ctrl));
    IMediaSeeking_Release(seeking); IMediaEvent_Release(events); IMediaControl_Release(ctrl);
    IBaseFilter_Release(split); IBaseFilter_Release(source); IGraphBuilder_Release(graph);
    CloseHandle(old_sample_event);CoUninitialize();
    return 0;
}
'''
    path.write_text(pre+sample+body+newmain)

SAMPLE=re.compile(r"SEEK_SAMPLE id=(\d+) pts=(-?\d+) end=(-?\d+) preroll=([01]) discontinuity=([01]) tid=(\d+)$")
SEGMENT=re.compile(r'sink_NewSegment .* L"Video tap":L"Input", start ([0-9.]+), stop ([0-9.]+), rate ([0-9.e+\-]+)\.')
def require(cond,message):
    if not cond: raise ValueError(message)

def verify(trace):
    lines=trace.splitlines()
    def positions(pattern):return [i for i,l in enumerate(lines) if re.search(pattern,l)]
    configured=positions(r"^SEEK_CONTROL configured .*target=16400000$")
    requests=positions(r"^SEEK_CONTROL request target=16400000 old_position=(-?\d+) tid=\d+$")
    returns=positions(r"^SEEK_CONTROL returned hr=00000000 target=16400000$")
    completed=positions(r"^SEEK_CONTROL completion hr=00000000 event=1$")
    require(all(len(x)==1 for x in (configured,requests,returns,completed)),"control markers incomplete")
    request,returned,finish=requests[0],returns[0],completed[0]
    require(configured[0]<request<returned<finish,"control order")
    require("SEEK_INVALID" not in trace and "SEEK_CONTROL old_graph_completed" not in trace,"observer error or old EOS")
    old_position=int(re.search(r"old_position=(-?\d+)",lines[request])[1])
    require(0<=old_position<TARGET,"old graph position outside old window")
    old_and_new=[(i,SEGMENT.search(l)) for i,l in enumerate(lines[:finish]) if SEGMENT.search(l)]
    require(len(old_and_new)==2,"two segment transitions required")
    (old,oldmatch),(new,newmatch)=old_and_new
    require(int(Decimal(oldmatch[1])*10000000)==0 and int(Decimal(newmatch[1])*10000000)==TARGET and
            Decimal(oldmatch[3])==Decimal(newmatch[3])==1,"wrong NewSegment starts or rate")
    require(int(Decimal(newmatch[2])*10000000)>TARGET,"new segment stop must follow target")
    begin=[i for i in positions(r'sink_BeginFlush .* L"Video tap":L"Input"') if i<finish]
    end=[i for i in positions(r'sink_EndFlush .* L"Video tap":L"Input"') if i<finish]
    require(len(begin)==len(end)==1 and old<request<begin[0]<end[0]<new<finish,"flush transition absent/reordered")
    eos=[i for i in positions(r'sink_EndOfStream .* L"Video tap":L"Input"') if i<finish]
    require(len(eos)==1 and new<eos[0]<finish,"old EOS or missing new EOS")
    observed=[]
    for i,l in enumerate(lines):
        m=SAMPLE.fullmatch(l)
        if not m:continue
        fid,pts,stop,preroll,disc,tid=map(int,m.groups())
        require(0<=fid<60 and stop-pts==400000,"invalid sample ID/duration")
        require(i<finish,"sample after completion")
        require(not begin[0]<i<new,"sample during flush/before new segment")
        require(i>old and i<eos[0],"sample outside segments")
        start=0 if i<begin[0] else TARGET
        # Negative-time preroll is not a visible target frame, but if produced must retain
        # the exact independent source clock. Never renormalize to the first observed sample.
        require(pts==EXPECTED_PTS[fid]-start,"incorrect segment-relative PTS for ID "+str(fid))
        observed.append(dict(line=i,id=fid,pts=pts,end=stop,preroll=preroll,discontinuity=disc,tid=tid,segment=start))
    oldvisible=[s for s in observed if s["segment"]==0 and s["pts"]>=0 and not s["preroll"]]
    newvisible=[s for s in observed if s["segment"]==TARGET and s["pts"]>=0 and not s["preroll"]]
    require(any(s["id"]>=2 and s["line"]<request for s in oldvisible),"no independently observed old running sample")
    require([s["id"] for s in oldvisible]==list(range(len(oldvisible))) and all(s["id"]<40 for s in oldvisible),
            "wrong old prefix or seek too late")
    require([s["id"] for s in newvisible]==list(range(40,60)),"inexact new visible frame IDs/order")
    # Only inspect compressed inputs on the actual unique MPEG2 decoder.
    ids=re.findall(r":trace:dmo:transform_create created transform (\S+) codec=mpeg2video\s*$",trace,re.M)
    require(len(ids)==1,"decoder not uniquely attributable")
    identity=re.escape(ids[0])
    paired=[]
    for i,l in enumerate(lines):
        m=re.search(r":trace:dmo:transform_push_input transform "+identity+r" size \d+ pts -?\d+ flags (0x[0-9a-fA-F]+|[0-9]+)\s*$",l)
        if m and int(m[1],0)&0x100:paired.append(i)
    require(any(i<request for i in paired) and any(i>new for i in paired),"paired compressed input absent in either segment")
    flush=positions(r":trace:dmo:transform_flush transform "+identity+r"(?:\s|$)")
    require(any(begin[0]<i<new for i in flush),"no actual decoder flush around seek")
    require("winegstreamer.dll" not in trace.lower(),"foreign backend")
    return dict(old_count=len(oldvisible),new_count=len(newvisible),observations=observed,paired_before=sum(i<request for i in paired),
                paired_after=sum(i>new for i in paired),segment_lines=[old,new],flush_lines=[begin[0],end[0]],eos_line=eos[0])

def selftest():
    # Same-stream ordering, known exact independent fixture clock. Synthetic test only.
    t=[
        'SEEK_CONTROL configured duration=24000000 target=16400000',
        '0184:trace:dmo:transform_create created transform 0xabc codec=mpeg2video',
        '0184:trace:quartz:sink_NewSegment pin 0x1 L"Video tap":L"Input", start 0.0, stop 2.4, rate 1.000000e+000.',
        '0184:trace:dmo:transform_push_input transform 0xabc size 10 pts 0 flags 0x100']
    def sample(fid,start,pre=0):
        pts=EXPECTED_PTS[fid]-start
        return f'SEEK_SAMPLE id={fid} pts={pts} end={pts+400000} preroll={pre} discontinuity=0 tid=10'
    t += [sample(i,0) for i in range(3)]
    t += ['SEEK_CONTROL request target=16400000 old_position=800000 tid=8',
          '0184:trace:quartz:sink_BeginFlush pin 0x1 L"Video tap":L"Input".',
          '0184:trace:dmo:transform_flush transform 0xabc',
          '0184:trace:quartz:sink_EndFlush pin 0x1 L"Video tap":L"Input".',
          'SEEK_CONTROL returned hr=00000000 target=16400000',
          '0184:trace:quartz:sink_NewSegment pin 0x1 L"Video tap":L"Input", start 1.64, stop 2.4, rate 1.000000e+000.',
          '0184:trace:dmo:transform_push_input transform 0xabc size 10 pts 0 flags 0x100',sample(39,TARGET,1)]
    t += [sample(i,TARGET) for i in range(40,60)]
    t += ['0184:trace:quartz:sink_EndOfStream pin 0x1 L"Video tap":L"Input".','SEEK_CONTROL completion hr=00000000 event=1']
    verify("\n".join(t))
    cases=[
     [x for x in t if x!=sample(2,0)],
     [x for x in t if "sink_EndFlush" not in x],
     t[:9]+[sample(3,0)]+t[9:],
     [sample(0,TARGET) if x==sample(40,TARGET) else x for x in t],
     [sample(40,0) if x==sample(40,TARGET) else x for x in t],
     [x for x in t if x!=sample(59,TARGET)],
     [x for x in t if ":trace:dmo:transform_flush " not in x],
     t[:7]+['0184:trace:quartz:sink_EndOfStream pin 0x1 L"Video tap":L"Input".']+t[7:],
    ]
    for test in cases:
        try: verify("\n".join(test))
        except ValueError:continue
        raise AssertionError("false pass in mutation control")
    print("SEEK_ORACLE_CONTROL_PASS",1+len(cases))

def runtime():
    out=Path("results").resolve()
    fixture(out)
    if sys.argv[1:]==["--fixtures"]:return
    rows=[]
    for bits in (32,64):
        row={"bits":bits,"status":"INCOMPLETE"}
        stdout=out/f"pe{bits}.stdout"; stderr=out/f"pe{bits}.trace"
        try:
            env=dict(os.environ,WINEDEBUG="-all,+quartz,+dmo,+loaddll,+strmbase")
            with stdout.open("wb") as a, stderr.open("wb") as b:
                p=sp.run(["timeout","-k","3","38",os.environ["WINELOADER"],f"./ds{bits}.exe","seek.ts"],
                         env=env,stdout=a,stderr=b,timeout=43)
            row["rc"]=p.returncode
            data=stderr.read_bytes()
            row["trace_sha256"]=hashlib.sha256(data).hexdigest()
            require(len(data)<64_000_000,"trace too large")
            text=data.decode(errors="replace").replace("\r","")
            row["raw_observations"]=[dict(id=int(m[1]),pts=int(m[2]),end=int(m[3]),preroll=int(m[4]),
                                              discontinuity=int(m[5]),tid=int(m[6]))
                                      for line in text.splitlines() if (m:=SAMPLE.fullmatch(line))]
            row["control_markers"]=[line for line in text.splitlines() if line.startswith("SEEK_CONTROL")]
            if p.returncode in (77,78):
                row["status"]="UNSUPPORTED_OR_OLD_EOS"
                row["reason"]="seek support absent or old stream already completed"
            else:
                require(p.returncode==0,"observer exit "+str(p.returncode))
                row.update(verify(text),status="PASS")
        except Exception as exc:
            row.update(status="FAIL",reason=repr(exc))
        rows.append(row)
        (out/"seek-matrix.json").write_text(json.dumps(rows,indent=2))
    require(all(r["status"]=="PASS" for r in rows),"active seek runtime gate failed; inspect retained trace")
    print("ACTIVE_SEEK_GATE_PASS")

if __name__=="__main__":
    if sys.argv[1:]==["--instrument"]:instrument()
    elif sys.argv[1:]==["--selftest"]:selftest()
    else:runtime()
