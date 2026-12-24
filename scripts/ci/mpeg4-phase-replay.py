#!/usr/bin/env python3
"""Localized MPEG4/AVI DS timeout reproduction, no Wine source/rebuild changes."""
import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess as sp
import sys
import time
from decimal import Decimal
from pathlib import Path

ORIGINAL = (
    "af7edf07d4772285da7ee045b884797fa2d7858ca1dc3e23fd251efcd67cae3a",
    "9944a47e4c16a50be392e69e25dcce24d0db5b313f5d593147a24ac5d3b71e50",
)
PICTURES = "IPPPPPPPIPPP"
PROBE_BLOBS = {"ds.c":"1a3b3089b749e8396eb8be7732da79cf3706e33a",
               "batch.py":"4168c2654545bd8a4b6404b87e69f65c7e614aee",
               "verify.py":"58bd646cdd56484928f2844d16df2586974f2b33"}
PT = list(range(0,4800000,400000))
PHASES = ["main.begin","graph.ready","run.begin","run.end","wait.begin","wait.end",
          "stop.begin","stop.end","release.events.begin","release.events.end",
          "release.control.begin","release.control.end","release.split.begin","release.split.end",
          "release.source.begin","release.source.end","release.graph.begin","release.graph.end",
          "couninit.begin","couninit.end","main.return"]
PHASE_PATTERN = r"^PHASE ([a-z.]+) tick=(\d+) hr=([0-9a-f]{8}) aux=(\d+)$"

def require(ok,msg):
    if not ok: raise ValueError(msg)

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def blob(p):
    b=p.read_bytes();return hashlib.sha1(f"blob {len(b)}\0".encode()+b).hexdigest()

def instrument(source):
    # Do not alter the graph, codec selection, input, callback, WaitForCompletion timeout,
    # or order of Stop/Release calls. Atomic writes stay separate from debug stderr.
    def replace(a,b):
        nonlocal source
        require(source.count(a)==1,"pinned probe anchor")
        source=source.replace(a,b)
    replace("int main(int argc, char **argv) {",r'''static void phase(const char *name, HRESULT hr, ULONG aux)
{
    char buf[160];
    DWORD written=0;
    int n=snprintf(buf,sizeof(buf),"PHASE %s tick=%llu hr=%08lx aux=%lu\n",
        name,(unsigned long long)GetTickCount64(),(unsigned long)(DWORD)hr,(unsigned long)aux);
    MUST(n>0 && n<(int)sizeof(buf));
    MUST(WriteFile(GetStdHandle(STD_OUTPUT_HANDLE),buf,(DWORD)n,&written,NULL) && written==(DWORD)n);
}
int main(int argc, char **argv) {''')
    replace("    setvbuf(stdout,NULL,_IONBF,0);","    setvbuf(stdout,NULL,_IONBF,0);\n    phase(\"main.begin\",0,0);")
    replace('''    OK(IMediaControl_Run(ctrl));
    HRESULT result=IMediaEvent_WaitForCompletion(events,15000,&code);
    OK(IMediaControl_Stop(ctrl));''','''    phase("graph.ready",0,0);
    phase("run.begin",0,0);
    HRESULT run_hr=IMediaControl_Run(ctrl);
    phase("run.end",run_hr,0);
    OK(run_hr);
    phase("wait.begin",0,0);
    HRESULT result=IMediaEvent_WaitForCompletion(events,15000,&code);
    phase("wait.end",result,(ULONG)code);
    phase("stop.begin",0,0);
    HRESULT stop_hr=IMediaControl_Stop(ctrl);
    phase("stop.end",stop_hr,0);
    OK(stop_hr);''')
    replace('''    IMediaEvent_Release(events); IMediaControl_Release(ctrl); IBaseFilter_Release(split);
    IBaseFilter_Release(source); IGraphBuilder_Release(graph); CoUninitialize();
    return 0;''','''    phase("release.events.begin",0,0);
    ULONG refs=IMediaEvent_Release(events);
    phase("release.events.end",0,refs);
    phase("release.control.begin",0,0);
    refs=IMediaControl_Release(ctrl);
    phase("release.control.end",0,refs);
    phase("release.split.begin",0,0);
    refs=IBaseFilter_Release(split);
    phase("release.split.end",0,refs);
    phase("release.source.begin",0,0);
    refs=IBaseFilter_Release(source);
    phase("release.source.end",0,refs);
    phase("release.graph.begin",0,0);
    refs=IGraphBuilder_Release(graph);
    phase("release.graph.end",0,refs);
    phase("couninit.begin",0,0);
    CoUninitialize();
    phase("couninit.end",0,0);
    phase("main.return",0,0);
    return 0;''')
    return source

def packet_witness(path):
    data=json.loads(sp.check_output(["ffprobe","-v","error","-select_streams","v:0",
       "-show_streams","-show_packets","-show_data_hash","sha256","-show_entries",
       "stream=codec_name,time_base:packet=pts,dts,duration,pts_time,dts_time,duration_time,size,flags,data_hash",
       "-of","json",str(path)],timeout=20))
    require(len(data["streams"])==1 and data["streams"][0]["codec_name"]=="mpeg4","packet codec")
    packets=data["packets"]
    require(len(packets)==12,"packet count")
    def time(p,k):return int(Decimal(p[k])*10_000_000)
    require([time(p,"pts_time") for p in packets]==PT and [time(p,"dts_time") for p in packets]==PT
            and all(time(p,"duration_time")==400000 for p in packets),"packet time/duration")
    require(all(int(p["size"])>0 and re.fullmatch(r"SHA256:[0-9a-f]{64}",p["data_hash"]) for p in packets),
            "packet SHA256")
    return data

def make_fixtures(probes,evidence):
    for file,digest in PROBE_BLOBS.items():require(blob(probes/file)==digest,"observer blob "+file)
    sys.path.insert(0,str(probes))
    import batch
    (evidence/"ffmpeg-version.txt").write_bytes(sp.check_output(["ffmpeg","-version"],timeout=10))
    fixtures=[]
    for tail in (0,1):
        copies=[]
        for i in (1,2):
            f,meta=batch.generate("video","mpeg4","mpeg4","avi",tail)
            path=evidence/f"fixture-tail{tail}-copy{i}.avi"
            shutil.copyfile(f,path)
            require(sha(path)==meta["sha256"],"fixture copy")
            require(meta["pictures"]==PICTURES and meta["source_pts"]==PT,"native IDs/pictures/timeline")
            copies.append(dict(file=path.name,meta=meta,packet_witness=packet_witness(path)))
        require(copies[0]["meta"]["pictures"]==copies[1]["meta"]["pictures"]
                and copies[0]["meta"]["source_pts"]==copies[1]["meta"]["source_pts"]
                and copies[0]["packet_witness"]==copies[1]["packet_witness"],"regenerated packet semantics")
        actual=[c["meta"]["sha256"] for c in copies]
        exact=actual==[ORIGINAL[tail]]*2
        # Previous matrix retained old whole-file SHA and decoded metadata, not packet bytes.
        # A mismatch cannot be claimed as exact original replay even if two new copies agree.
        fixture=dict(tail=tail,original_sha256=ORIGINAL[tail],actual_sha256=actual,exact=exact,
                     identity="EXACT_ORIGINAL" if exact else "SEMANTIC_REGENERATED_NOT_ORIGINAL",
                     copies=copies)
        (evidence/f"fixture-tail{tail}.json").write_text(json.dumps(fixture,indent=2))
        fixtures.append(fixture)
    return fixtures

def read_phases(stdout):
    return [(name,int(tick),int(hr,16),int(aux)) for name,tick,hr,aux in
            re.findall(PHASE_PATTERN,stdout.replace("\r",""),re.M)]

def oracle(stdout,trace,rc,tail):
    phases=read_phases(stdout)
    names=[p[0] for p in phases]
    require(rc==0,f"probe exit {rc}; last phase {names[-1] if names else 'none'}")
    require(names==PHASES,"phase sequence")
    require(all(b[1]>=a[1] for a,b in zip(phases,phases[1:])),"phase clock order")
    byname={p[0]:p for p in phases}
    require(byname["run.end"][2] in (0,1),"Run return")
    require(byname["wait.end"][2:]==(0,1),"WaitForCompletion EC_COMPLETE")
    require(byname["stop.end"][2]==0,"Stop return")
    require(byname["release.graph.end"][3]==0,"graph last release did not reach zero")
    require(all(p[2]==0 for p in phases if p[0] not in ("run.end","wait.end","stop.end")),"phase status")
    ids=list(range(11))+[63 if tail else 11]
    frames=[tuple(map(int,t)) for t in re.findall(r"^QUARTZ_FRAME index=(\d+) id=(\d+) pts=(-?\d+) end=(-?\d+)$",
                                                 stdout.replace("\r",""),re.M)]
    require(frames==[(i,k,p,p+400000) for i,(k,p) in enumerate(zip(ids,PT))],"exact IDs/PTS/end")
    obs=re.findall(r"^QUARTZ_OBS event=(\d+) video=(\d+) vad=(\d+) vspan=(\d+) badv=(\d+) ",
                   stdout.replace("\r",""),re.M)
    require(obs==[("1","12","11","4400000","0")],"completion/readback")
    require(stdout.index("QUARTZ_FRAME index=11")<stdout.index("PHASE wait.end")
            and stdout.index("PHASE stop.end")<stdout.index("QUARTZ_OBS")
            <stdout.index("PHASE release.events.begin"),"frame/EC_COMPLETE/Stop/observer order")
    require("winegstreamer.dll" not in trace.lower() and "quartz.dll" in trace.lower()
            and "winedmo.dll" in trace.lower(),"actual backend")
    identity=re.findall(r"created transform (\S+) codec=mpeg4\s*$",trace,re.M)
    require(len(identity)==1,"unique MPEG4 transform")
    ident=re.escape(identity[0])
    pushes=[(n,int(m[1],0)) for n,l in enumerate(trace.splitlines()) if
            (m:=re.search(r"transform_push_input transform "+ident+r" size \d+ pts -?\d+ flags (0x[0-9a-fA-F]+|0)\s*$",l))]
    drains=[n for n,l in enumerate(trace.splitlines()) if re.search(r"transform_drain transform "+ident+r"(?:\s|$)",l)]
    require(pushes and drains and pushes[-1][0]<drains[0] and all(not flag&0x200 for _,flag in pushes),
            "MPEG4 input before drain, H264-only flag absent")
    return {"phases":phases,"frame_count":len(frames),"input_count":len(pushes),"drain_count":len(drains),
            "wait_ms":byname["wait.end"][1]-byname["wait.begin"][1],
            "stop_ms":byname["stop.end"][1]-byname["stop.begin"][1],
            "teardown_ms":byname["couninit.end"][1]-byname["release.events.begin"][1]}

def compile_probes(source,evidence,compiler_suffix="gcc"):
    for bits,triplet,fmt in ((32,"i686-w64-mingw32","pei-i386"),(64,"x86_64-w64-mingw32","pei-x86-64")):
        dst=Path(f"ds{bits}.exe").resolve()
        sp.run([triplet+"-"+compiler_suffix,"-std=c11","-Wall","-Wextra","-Werror","-O2",
                str(source),"-o",str(dst),"-lstrmiids","-lole32","-lmfplat","-lmfreadwrite","-lmfuuid","-luuid"],check=True)
        info=sp.check_output([triplet+"-objdump","-f",str(dst)],text=True)
        require("file format "+fmt in info,"observer PE bitness")
        (evidence/f"pe{bits}-objdump.txt").write_text(info)

def run_command(cmd,env,stdout,stderr=None,timeout=31):
    start=time.monotonic()
    with stdout.open("wb") as o:
        if stderr:
            with stderr.open("wb") as e:
                try:rc=sp.run(cmd,env=env,stdout=o,stderr=e,timeout=timeout).returncode
                except sp.TimeoutExpired:rc=125
        else:
            try:rc=sp.run(cmd,env=env,stdout=o,stderr=sp.STDOUT,timeout=timeout).returncode
            except sp.TimeoutExpired:rc=125
    return rc,round(time.monotonic()-start,3)

def scenario(name,tests,install,evidence,rows,enhanced=False):
    pfx=(Path.cwd()/name/"pfx").resolve();home=pfx.parent/"home";home.mkdir(parents=True)
    case_identity=(pfx.parent.stat().st_dev,pfx.parent.stat().st_ino)
    require(not pfx.exists() and not pfx.is_symlink(),"fresh prefix path")
    env=dict(os.environ,WINEPREFIX=str(pfx),HOME=str(home),WINEDLLOVERRIDES="winemenubuilder.exe,mscoree,mshtml=d",
             WINESERVER=str(install/"bin/wineserver"),WINELOADER=str(install/"bin/wine"),WINEDEBUG="-all")
    for k in ("WINEARCH","WINEDLLPATH"):env.pop(k,None)
    status,secs=run_command(["timeout","--kill-after=5s","90s",env["WINELOADER"],"wineboot.exe","-u"],env,
                             evidence/(name+"-startup.log"),timeout=97)
    boot=dict(scenario=name,phase="wineboot",rc=status,seconds=secs)
    (evidence/(name+"-startup.json")).write_text(json.dumps(boot,indent=2))
    try:
        if status!=0:
            for bits,tail in tests:rows.append(dict(scenario=name,bits=bits,tail=tail,status="BOOT_FAILED",rc=status))
            return
        env["WINEDEBUG"]="-all,+dmo,+loaddll"+(",+quartz" if enhanced else "")
        for bits,tail in tests:
            label=f"{name}-ds{bits}-tail{tail}"
            stdout=evidence/(label+".stdout");trace=evidence/(label+".trace")
            # Original extra-lane timeout unchanged. Use exact original relative executable/fixture name.
            fixture=Path(f"sample{tail}.avi").resolve()
            shutil.copyfile(evidence/f"fixture-tail{tail}-copy1.avi",fixture)
            require(sha(fixture)==sha(evidence/f"fixture-tail{tail}-copy1.avi"),"runtime fixture bytes")
            rc,secs=run_command(["timeout","-k","2","26",env["WINELOADER"],f"./ds{bits}.exe",fixture.name],
                                env,stdout,trace,timeout=31)
            out=stdout.read_text(errors="replace");raw=trace.read_text(errors="replace")
            phases=read_phases(out)
            observed=[tuple(map(int,t)) for t in re.findall(
                r"^QUARTZ_FRAME index=(\d+) id=(\d+) pts=(-?\d+) end=(-?\d+)$",out.replace("\r",""),re.M)]
            expected=[(i,k,pt,pt+400000) for i,(k,pt) in enumerate(
                zip(list(range(11))+[63 if tail else 11],PT))]
            row=dict(scenario=name,bits=bits,tail=tail,enhanced=enhanced,rc=rc,seconds=secs,fixture_sha256=sha(fixture),
                     last_phase=phases[-1][0] if phases else None,phases=phases,
                     observed_frame_count=len(observed),observed_exact_readback=observed==expected,
                     stdout_sha256=sha(stdout),trace_sha256=sha(trace))
            try:row.update(oracle(out,raw,rc,tail),status="PASS")
            except ValueError as e:row.update(status="FAIL",reason=str(e))
            rows.append(row);(evidence/"matrix.json").write_text(json.dumps(rows,indent=2))
            print(label,row["status"],"rc",rc,"phase",row["last_phase"],flush=True)
    finally:
        env["WINEDEBUG"]="-all"
        rc_k,sec_k=run_command(["timeout","-k","2","8",env["WINESERVER"],"-k"],env,evidence/(name+"-kill.log"),timeout=12)
        rc_w,sec_w=run_command(["timeout","-k","2","8",env["WINESERVER"],"-w"],env,evidence/(name+"-wait-server.log"),timeout=12)
        cleanup=dict(kill_rc=rc_k,wait_rc=rc_w,kill_seconds=sec_k,wait_seconds=sec_w,
                     prefix_removed=False)
        try:
            require(rc_w==0,"Wine server not quiescent")
            if pfx.exists() or pfx.is_symlink():
                st=pfx.lstat()
                parent=pfx.parent.stat()
                require(pfx.parent.parent==Path.cwd().resolve() and pfx.name=="pfx"
                        and pfx.resolve()==pfx and stat.S_ISDIR(st.st_mode)
                        and st.st_uid==os.getuid() and st.st_dev==parent.st_dev
                        and (parent.st_dev,parent.st_ino)==case_identity
                        and not install.is_relative_to(pfx) and not evidence.is_relative_to(pfx)
                        and shutil.rmtree.avoids_symlink_attacks,"owned disposable prefix")
                shutil.rmtree(pfx)
                require(not pfx.exists() and not pfx.is_symlink(),"prefix removal")
                cleanup["prefix_removed"]=True
            elif status==0:
                raise ValueError("successful startup missing fresh prefix")
        except (OSError,ValueError) as e:
            cleanup["error"]=str(e)
            rows.append(dict(scenario=name,status="SERVER_CLEANUP_FAILED",rc=rc_w,reason=str(e)))
            raise
        finally:
            (evidence/(name+"-cleanup.json")).write_text(json.dumps(cleanup,indent=2))
            (evidence/"matrix.json").write_text(json.dumps(rows,indent=2))
        # Keep only logs/fixtures; subsequent lanes cannot exhaust disk on old prefixes.

def main():
    a=argparse.ArgumentParser()
    a.add_argument("probes",type=Path);a.add_argument("evidence",type=Path)
    a.add_argument("--install",type=Path);a.add_argument("--prepare-only",action="store_true")
    a.add_argument("--compiler-suffix",default="gcc")
    x=a.parse_args()
    probes=x.probes.resolve();evidence=x.evidence.resolve();evidence.mkdir(exist_ok=True)
    require(blob(probes/"ds.c")==PROBE_BLOBS["ds.c"],"pinned ds source")
    source=Path("ds-phase.c").resolve()
    source.write_text(instrument((probes/"ds.c").read_text()))
    shutil.copyfile(source,evidence/"ds-phase.c")
    compile_probes(source,evidence,x.compiler_suffix)
    fixtures=make_fixtures(probes,evidence)
    if x.prepare_only:
        print("PREPARE_ONLY fixture identities",[f["identity"] for f in fixtures]);return
    require(x.install and os.environ["RUNNER_ENVIRONMENT"]=="github-hosted","hosted replay only")
    install=x.install.resolve()
    rows=[]
    for tail in (0,1):
        for bits in (32,64):scenario(f"fresh-{bits}-{tail}",[(bits,tail)],install,evidence,rows)
    scenario("warm-tail0",[(32,0),(64,0)],install,evidence,rows)
    primary=rows[:]
    # Additional trace on a separate fresh prefix only for diagnostic localization.
    # Never replace the original primary status with this result.
    localized=set()
    for r in primary:
        if r.get("status")!="FAIL" or r["scenario"] in localized:continue
        localized.add(r["scenario"])
        cases=[(32,0),(64,0)] if r["scenario"]=="warm-tail0" else [(r["bits"],r["tail"])]
        scenario("trace-"+r["scenario"],cases,install,evidence,rows,enhanced=True)
    (evidence/"matrix.json").write_text(json.dumps(rows,indent=2))
    status=[r["status"] for r in primary]
    exact=all(f["exact"] for f in fixtures)
    (evidence/"summary.md").write_text("Original extra MPEG4 DS64/tail0 rc124 remains historical failure.\n"
      +f"Primary phase replay: {status}; exact prior fixture bytes: {exact}.\n"
      +"Fresh prefixes: four; warm original DS32 then DS64 tail0 sequence: two.\n")
    require(len(primary)==6 and all(r["status"]=="PASS" for r in primary),"primary phase replay")
    require(exact,"semantic-only fixtures cannot establish exact same-input replay")
    print("MPEG4_PHASE_RUNTIME_PASS 6/6")

if __name__=="__main__":main()
