"""Additional MPEG-2 TS timing tests, using unchanged playback/trace oracle."""
import collections
import hashlib
import json
from fractions import Fraction
from pathlib import Path
import subprocess as sp
import sys

def check(ok, msg):
    if not ok:
        raise ValueError(msg)

def call(args, **kw):
    p = sp.run(args, stdout=sp.PIPE, stderr=sp.PIPE, timeout=30, **kw)
    check(p.returncode == 0, p.stderr[-400:].decode(errors="replace"))
    return p.stdout

def fixture(bf, variable, tail):
    seq = list(range(11)) + [63 if tail else 11]
    raw = b"".join((b"".join(bytes([255 if k & (1 << i) else 0])*24 for i in range(6)) +
                    bytes([96])*16)*120 for k in seq)
    f = f"variant-{bf}-{variable}-{tail}.ts"
    ff = ["ffmpeg","-y","-nostdin","-loglevel","error","-filter_threads","1","-threads","1"]
    opts = ["-vf","setpts=N+floor(N/3)","-fps_mode","passthrough"] if variable else []
    call(ff+["-f","rawvideo","-pix_fmt","gray","-s","160x120","-framerate","25",
             "-i","pipe:0",*opts,"-c:v","mpeg2video","-threads","1","-pix_fmt","yuv420p",
             "-bf",str(bf),f],input=raw)
    data = call(ff+["-i",f,"-map","0:v","-pix_fmt","gray","-fps_mode","passthrough","-f","rawvideo","-"])
    check(len(data)==12*19200, "host count")
    for j,k in enumerate(seq):
        for i in range(6):
            v=data[j*19200+60*160+12+24*i]
            check(v>180 if k&(1<<i) else v<70, ("host ID",j,i,v))
    frames=json.loads(call(["ffprobe","-v","error","-select_streams","v:0","-show_frames",
                            "-show_entries","frame=best_effort_timestamp_time,pict_type",
                            "-of","json",f]))["frames"]
    check(len(frames)==12 and all("best_effort_timestamp_time" in x for x in frames), "source timestamps absent")
    t=[int(Fraction(x["best_effort_timestamp_time"])*10000000) for x in frames]
    pic="".join(x["pict_type"] for x in frames)
    check(("B" in pic)==bool(bf), "wrong B-frame fixture")
    check([b-a for a,b in zip(t,t[1:])] ==
          [400000*(1+int(bool(variable) and i%3==0)) for i in range(1,12)], "wrong source cadence")
    return f,dict(source_pts=t,pictures=pic,sha256=hashlib.sha256(Path(f).read_bytes()).hexdigest())

def main():
    from batch import run
    dry=sys.argv[1:]==["--fixtures"]
    out=Path("results"); out.mkdir(exist_ok=True)
    rows=[dict(kind="video",codec="mpeg2video",encoder="mpeg2video",ext="ts",api="DS",bits=n,
               bframes=bf,variable=var,tail=b,status="NOT_RUN",reason="pending")
          for bf,var in ((0,0),(0,1),(2,1)) for b in (0,1) for n in (32,64)]
    check(len(rows)==12,"exact variant matrix contract")
    def save():
        (out/"matrix.json").write_text(json.dumps(rows,indent=1))
        counts=collections.Counter(r["status"] for r in rows)
        (out/"summary.md").write_text("### MPEG-2 no-B/nonuniform timing variants\n"+str(dict(counts))+"\n"+
            "\n".join(f'{r["bits"]}bit B={r["bframes"]} variable={r["variable"]} tail={r["tail"]} {r["status"]}: {r["reason"]}' for r in rows)+"\n")
    save()
    for bf,var in ((0,0),(0,1),(2,1)):
        for b in (0,1):
            group=[r for r in rows if (r["bframes"],r["variable"],r["tail"])==(bf,var,b)]
            try:
                f,meta=fixture(bf,var,b)
            except Exception as ex:
                for r in group:r.update(status="FAIL",reason="fixture: "+str(ex)[:400])
                save()
                continue
            for r in group:
                r.update(meta,reason="fixtures only" if dry else "")
                if not dry:
                    try:
                        run(r,f)
                        check(r["status"]=="PASS" and r["backend"]=="winedmo transform","required backend absent")
                    except Exception as ex:r.update(status="FAIL",reason=str(ex)[:400])
                print(r["bits"],bf,var,b,r["status"],r["reason"],flush=True)
                save()
    if dry:
        check(all(r["reason"]=="fixtures only" for r in rows),"fixture failure")
    else:
        check(all(r["status"]=="PASS" for r in rows),"variant media rows failed")
        print("BATCH_GATE_PASS")

if __name__=="__main__":
    main()
