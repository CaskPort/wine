#!/usr/bin/env python3
"""Targeted exact archive timeout phase evidence; never replace original results."""
import argparse,importlib.util,json,os,re,shutil,stat,subprocess as sp,sys,time
from pathlib import Path

TARGETS={"mpeg2":("mpeg2video","mpeg2video","mpg",14,"0f72900f0018a5e3be9c19720075399361baa007eb90d2dbf2b258e80682971d",5400000),
         "wmv2":("wmv2","wmv2","asf",26,"21b2c028806123fd32d2ef17fce35dab163ee819e57addae492d5239bb7c258a",0)}
WARM_HASH={"mpeg2":("d4f9ce14131923600f5762f1d1b0e3c5c09c3250dd276980c59e5fa0a41d4dab","01159f2ddfe4c6b5ffa90ed619ddb90db52fff1a2dfabdb766a7495043f24e98"),
           "wmv2":("af7edf07d4772285da7ee045b884797fa2d7858ca1dc3e23fd251efcd67cae3a","9944a47e4c16a50be392e69e25dcce24d0db5b313f5d593147a24ac5d3b71e50")}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def module(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def frame_rows(stdout):
    return [tuple(map(int,r)) for r in re.findall(r"^QUARTZ_FRAME index=(\d+) id=(\d+) pts=(-?\d+) end=(-?\d+)$",stdout.replace("\r",""),re.M)]
def classify(stdout,trace,rc,target,phase):
    p=phase.read_phases(stdout)
    names=[x[0] for x in p]
    start=TARGETS[target][-1]
    expected=[(i,i,start+i*400000,start+(i+1)*400000) for i in range(12)]
    actual=frame_rows(stdout)
    complete=actual==expected
    valid=bool(names) and names==phase.PHASES[:len(names)] and all(b[1]>=a[1] for a,b in zip(p,p[1:]))
    frame_order=not complete or ("PHASE wait.end" not in stdout or stdout.index("QUARTZ_FRAME index=11")<stdout.index("PHASE wait.end"))
    result=dict(rc=rc,last_phase=names[-1] if names else None,phase_sequence_valid=valid,
                frame_count=len(actual),exact_frames=complete,phase_events=p,
                prior_case="timeout after exact frames with no QUARTZ_OBS")
    if rc!=0:
        result["status"]="TIMEOUT" if rc in (124,125,137) else "FAIL"
        if not valid or not frame_order:result["status"]="INVALID_PHASE"
        return result
    require(valid and names==phase.PHASES and complete and frame_order,"full phase or frame witness")
    byname={x[0]:x for x in p}
    require(byname["run.end"][2] in (0,1) and byname["wait.end"][2:]==(0,1)
            and byname["stop.end"][2]==0 and byname["release.graph.end"][3]==0,"completion/stop/release")
    require(all(x[2]==0 for x in p if x[0] not in ("run.end","wait.end","stop.end")),"phase status")
    obs=re.findall(r"^QUARTZ_OBS event=(\d+) video=(\d+) vad=(\d+) vspan=(\d+) badv=(\d+) ",stdout.replace("\r",""),re.M)
    require(len(obs)==1 and obs[0][:3]==("1","12","11") and obs[0][4]=="0","exact completion")
    require(stdout.index("PHASE stop.end")<stdout.index("QUARTZ_OBS")<stdout.index("PHASE release.events.begin"),"observer ordering")
    require("quartz.dll" in trace.lower() and "winedmo.dll" in trace.lower() and "winegstreamer.dll" not in trace.lower(),"actual backend")
    identities=re.findall(r"created transform (\S+) codec="+TARGETS[target][0]+r"\s*$",trace,re.M)
    require(len(identities)==1,"unique target decoder identity")
    ident=re.escape(identities[0])
    result["drain_count"]=len(re.findall(r"transform_drain transform "+ident+r"(?:\s|$)",trace,re.M))
    if target=="mpeg2":require(result["drain_count"]>0,"target transform drain")
    result["status"]="PASS"
    return result

def run_case(args):
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted","hosted only")
    probes=args.probes.resolve();install=args.install.resolve();out=args.out.resolve()
    phase_path=args.phase.resolve();out.mkdir()
    phase=module(phase_path,"phase")
    for k,v in phase.PROBE_BLOBS.items():require(phase.blob(probes/k)==v,"observer pin "+k)
    work=Path.cwd().resolve()
    pfx=work/"pfx";home=work/"home"
    require(not pfx.exists() and not home.exists(),"fresh prefix")
    home.mkdir();parentid=(work.stat().st_dev,work.stat().st_ino)
    for file in probes.iterdir():
        if file.is_file():shutil.copyfile(file,work/file.name)
    sp.run(["bash","compile.sh"],check=True,timeout=120)
    (out/"ds-phase.c").write_text(phase.instrument((work/"ds.c").read_text()))
    sp.run(["i686-w64-mingw32-gcc","-std=c11","-Wall","-Wextra","-Werror","-O2",
            str(out/"ds-phase.c"),"-o","ds-phase.exe","-lstrmiids","-lole32","-lmfplat","-lmfreadwrite","-lmfuuid","-luuid"],check=True,timeout=45)
    (out/"probe-hashes.json").write_text(json.dumps({p.name:phase.sha(p) for p in work.glob("*.exe")},indent=2))
    if args.target=="wmv2":
        path=work/"batch.py";s=path.read_text()
        require(s.count('"2","14"')==s.count('timeout=20)')==1,"original extra timeout anchors")
        path.write_text(s.replace('"2","14"','"2","26"').replace('timeout=20)','timeout=31)'))
    sys.path.insert(0,str(work))
    import batch
    # Exact old helper imports verify and terminal from disposable fixture dir.
    env=dict(os.environ,HOME=str(home),WINEPREFIX=str(pfx),WINELOADER=str(install/"bin/wine"),WINESERVER=str(install/"bin/wineserver"),
             WINEDLLOVERRIDES="winemenubuilder.exe,mscoree,mshtml=d",WINEDEBUG="-all")
    for k in ("WINEARCH","WINEDLLPATH"):env.pop(k,None)
    os.environ.update(env)
    rows=[];status={}
    def save():
        (out/"case.json").write_text(json.dumps({"control_rows":rows,"target":status},indent=2))
    try:
        r,_=phase.run_command(["timeout","--kill-after=5s","90s",env["WINELOADER"],"wineboot.exe","-u"],env,out/"boot.log",timeout=97)
        require(r==0,"fresh wineboot")
        env["WINEDEBUG"]="-all,+dmo,+loaddll"
        os.environ["WINEDEBUG"]=env["WINEDEBUG"]
        if args.warm:
            codec,enc,ext=("mpeg1video","mpeg1video","mpg") if args.target=="mpeg2" else ("mpeg4","mpeg4","avi")
            for tail in (0,1):
                f,meta=batch.generate("video",codec,enc,ext,tail)
                require(meta["sha256"]==WARM_HASH[args.target][tail],"warm fixture exact SHA")
                if codec=="mpeg1video":
                    sizes=batch.call(["ffprobe","-v","error","-select_streams","v","-show_entries","packet=size","-of","csv=p=0",f]).splitlines()
                    meta["last_bytes"]=int(sizes[-1].split(b",")[0])
                for api in (("DS",) if args.target=="mpeg2" else ("DS","MF")):
                    for bits in (32,64):
                        row=dict(kind="video",codec=codec,encoder=enc,ext=ext,tail=tail,api=api,bits=bits,**meta)
                        try:batch.run(row,f)
                        except Exception as ex:row.update(status="FAIL",reason=str(ex))
                        rows.append(row);save()
                        expected="UNSUPPORTED" if api=="MF" else "PASS"
                        require(row["status"]==expected and (expected!="PASS" or row.get("backend")=="winedmo transform"),"warm control changed")
        codec,enc,ext,initial,expected,start=TARGETS[args.target]
        f,meta=batch.generate("video",codec,enc,ext,0)
        require(meta["sha256"]==expected and meta["source_pts"]==[start+i*400000 for i in range(12)],"exact target fixture")
        shutil.copyfile(f,out/("target."+ext))
        # Same path/argv as old target, but instrumented source. All earlier
        # controls used exact old binaries with the original deadlines.
        os.replace("ds-phase.exe","ds32.exe")
        env["WINEDEBUG"]="-all,+dmo,+loaddll"+(",+quartz" if args.extended else "")
        timeout=40 if args.extended else initial
        rc,sec=phase.run_command(["timeout","-k","2",str(timeout),env["WINELOADER"],"./ds32.exe",f],
                  env,out/"target.stdout",out/"target.trace",timeout=timeout+5)
        stdout=(out/"target.stdout").read_text(errors="replace").replace("\r","")
        trace=(out/"target.trace").read_text(errors="replace").replace("\r","")
        status.update(codec=codec,sha256=meta["sha256"],source_pts=meta["source_pts"],timeout=timeout,seconds=sec,
                      extended=args.extended,warm=args.warm)
        try:
            status.update(classify(stdout,trace,rc,args.target,phase))
            if status["status"]=="PASS":
                row=dict(kind="video",codec=codec,ext=ext,tail=0,api="DS",bits=32,**meta)
                if codec=="mpeg2video":require(bool(batch.paired_input_witness(trace)),"missing paired input")
                batch.validate(row,stdout,trace)
        except Exception as e:status.update(status="FAIL",reason=str(e),rc=rc,last_phase=(phase.read_phases(stdout) or [[None]])[-1][0])
        save()
    finally:
        r1,_=phase.run_command(["timeout","-k","2","8",env["WINESERVER"],"-k"],env,out/"kill.log",timeout=12)
        r2,_=phase.run_command(["timeout","-k","2","8",env["WINESERVER"],"-w"],env,out/"wait-server.log",timeout=12)
        require(r2==0,"Wine server not quiescent")
        if pfx.exists():
            st=pfx.lstat();pa=work.stat()
            require(pfx.parent==work and pfx.resolve()==pfx and stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid()
                    and st.st_dev==pa.st_dev and (pa.st_dev,pa.st_ino)==parentid and shutil.rmtree.avoids_symlink_attacks,
                    "unsafe prefix removal")
            shutil.rmtree(pfx)
        (out/"cleanup.json").write_text(json.dumps({"kill_rc":r1,"wait_rc":r2,"prefix_removed":not pfx.exists()}))
    return int(status.get("status")!="PASS")

def main():
    p=argparse.ArgumentParser();p.add_argument("target",choices=TARGETS);p.add_argument("probes",type=Path);p.add_argument("install",type=Path)
    p.add_argument("out",type=Path);p.add_argument("phase",type=Path);p.add_argument("--warm",action="store_true");p.add_argument("--extended",action="store_true")
    sys.exit(run_case(p.parse_args()))
if __name__=="__main__":main()
