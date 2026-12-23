from batch import check, paired_input_witness, validate, out, sp, os, Path, shutil, re
from variants import fixture
import collections,json,sys

def phase_run(row,f):
    ds=row["api"]=="DS"
    target=row["codec"]=="mpeg1video" and ds
    if target: shutil.copyfile(f,"fixture.mpg")
    Path("decoded.pcm").unlink(missing_ok=True)
    args=[] if target else ([f] if ds else [row["kind"],f])
    exe=row["api"].lower()+str(row["bits"])+".exe"
    probe=f'{row["api"]}/{row["bits"]}/{row["codec"]}/{row["ext"]}/{row["tail"]}'
    with (out/"probes.tsv").open("a") as log:
        print(probe,"attempt",sep="\t",file=log)
    p=sp.run(["timeout","-k","2","26",os.environ["WINELOADER"],"./"+exe,*args],
             capture_output=True,timeout=31)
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
    check(len(re.findall(r"^PHASE WAIT_END hr=0x00000000 event=1 elapsed=\d+$",stdout,re.M))==1,
          "no successful WaitForCompletion witness")
    check(all(stdout.splitlines().count("PHASE "+x)==1 for x in
          ("RUN_BEGIN","RUN_END","WAIT_BEGIN","STOP_BEGIN","STOP_END","RELEASE_BEGIN","RELEASE_END")),
          "missing or duplicate observer phase")
    validate(row,stdout,trace)
    row["status"]="PASS"

def main():
    dry=sys.argv[1:]==["--fixtures"]
    out=Path("results"); out.mkdir(exist_ok=True)
    rows=[dict(kind="video",codec="mpeg2video",encoder="mpeg2video",ext="ts",api="DS",bits=n,
               bframes=bf,variable=var,tail=b,status="NOT_RUN",reason="pending")
          for bf,var,b in ((0,0,0),(0,1,1)) for n in (32,64)]
    check(len(rows)==4,"exact variant matrix contract")
    def save():
        (out/"matrix.json").write_text(json.dumps(rows,indent=1))
        counts=collections.Counter(r["status"] for r in rows)
        (out/"summary.md").write_text("### MPEG-2 no-B/nonuniform timing variants\n"+str(dict(counts))+"\n"+
            "\n".join(f'{r["bits"]}bit B={r["bframes"]} variable={r["variable"]} tail={r["tail"]} {r["status"]}: {r["reason"]}' for r in rows)+"\n")
    save()
    for bf,var,b in ((0,0,0),(0,1,1)):
        group=[r for r in rows if (r["bframes"],r["variable"],r["tail"])==(bf,var,b)]
        try:
            f,meta=fixture(bf,var,b)
            check(meta["sha256"]=={(0,0):"af6fd3dc207920595e6c81c15ba7133a936b0b06cfc769861539715a44bc2a36",(1,1):"a4d25fac0834094df7b9c8e8df10198837daaa035b9fcf2d976e718b2e06c4cb"}[(var,b)],"hosted fixture bytes changed")
        except Exception as ex:
            for r in group:r.update(status="FAIL",reason="fixture: "+str(ex)[:400])
            save()
            continue
        for r in group:
            r.update(meta,reason="fixtures only" if dry else "")
            if not dry:
                try:
                    phase_run(r,f)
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
