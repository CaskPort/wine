#!/usr/bin/env python3
"""Exact one-candidate hosted archive consumer; no build, release or promotion."""
import datetime as dt
import hashlib,json,os,re,shutil,stat,subprocess as sp,sys,zipfile
from pathlib import Path
REPO="CaskPort/wine"; REPO_ID=1389904798
HEAD="2e4be8083105cc4b0d78220f5665ab6ad5999109"; TREE="651fd0a1616d65024bf249ae3540754a238fa3b1"
PARENT="ec073bfe28298e4d38174beef9e2d75d0e889343"
PATCH_TREE="fa5209f2a5b46572f064a5ad41cbf97211dc6ed4"
SERIES_SHA="4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3"
BRANCH="dot/diag-wine68-read-idle-candidate"; CONSUMER="dot/diag-wine68-read-idle-replay"
WORKFLOW_PATH=".github/workflows/wine68-read-idle-candidate.yml"
RUN=51996835019
ARCHIVE="wine-wow64.tar.zst"
INFO=(f"source_sha={HEAD}\nsource_ref=refs/heads/{BRANCH}\nrepository={REPO}\n"
      f"workflow={REPO}/{WORKFLOW_PATH}@refs/heads/{BRANCH}\nrun_id={RUN}\nrun_attempt=1\n"
      f"patch_tree_sha={PATCH_TREE}\nseries_sha256={SERIES_SHA}\nruntime_gate=not_run\n").encode()
EVIDENCE_NAMES={"build-evidence/"+n for n in (
    "lint.log","apply-check.log","apply.log","read-idle-model.log","fixture.json","BUILD-INFO.txt","SHA256SUMS","installed.sha256","elf.txt")} | {
    "boot/"+n for n in ("boot-step.log","pe32.log","pe64.log","tested-SHA256SUMS")}
FIXTURE="42ba7758ad99be58a3ce6d6f10d0fa7a50b28f2946c952a514cdbef24cb43fc0"
def require(ok,msg):
    if not ok:raise ValueError("READ_IDLE_SEAL: "+msg)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def hex64(s):return isinstance(s,str) and re.fullmatch(r"[0-9a-f]{64}",s) is not None
def sums(c):return f"{c['inner_sha256']}  {ARCHIVE}\n".encode()
def config(path):
    c=json.loads(path.read_text())
    require(set(c)=={"schema","run","job","workflow_id","candidate","evidence","inner_sha256"}
            and c["schema"]==1 and c["run"]==RUN,"config schema")
    require(type(c["job"]) is int and c["job"]>0 and type(c["workflow_id"]) is int and c["workflow_id"]>0
            and hex64(c["inner_sha256"]),"root-pinned producer identifiers and inner digest")
    for k in ("candidate","evidence"):
        a=c[k]
        require(isinstance(a,dict) and set(a)=={"id","bytes","sha256","expires"}
                and type(a["id"]) is int and a["id"]>0 and type(a["bytes"]) is int
                and 0<a["bytes"]<=(650_000_000 if k=="candidate" else 1_000_000)
                and hex64(a["sha256"]) and isinstance(a["expires"],str)
                and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",a["expires"]),"root-pinned "+k)
    require(c["candidate"]["id"]!=c["evidence"]["id"],"distinct artifact pins")
    return c
def context():
    e=os.environ
    require(e["GITHUB_REPOSITORY"]==REPO and e["GITHUB_REPOSITORY_ID"]==str(REPO_ID)
            and e["GITHUB_REF"]=="refs/heads/"+CONSUMER and e["RUNNER_ENVIRONMENT"]=="github-hosted"
            and e["GITHUB_EVENT_NAME"]=="push" and e["GITHUB_RUN_ATTEMPT"]=="1","consumer scope")
def one(job,name):
    found=[s for s in job["steps"] if s["name"]==name]
    require(len(found)==1 and found[0]["status"]=="completed" and found[0]["conclusion"]=="success","producer step "+name)
def verify_producer(run,commit,job,c):
    require(run["id"]==RUN and run["head_sha"]==HEAD and run["head_branch"]==BRANCH and run["run_attempt"]==1
            and run["repository"]["id"]==REPO_ID and run["head_repository"]["id"]==REPO_ID
            and run["event"]=="push" and run["path"]==WORKFLOW_PATH and run["workflow_id"]==c["workflow_id"]
            and run["status"]=="completed" and run["conclusion"]=="success","exact producer run")
    require(commit["sha"]==HEAD and commit["tree"]["sha"]==TREE and [p["sha"] for p in commit["parents"]]==[PARENT],"producer commit tree/parent")
    require(job["id"]==c["job"] and job["run_id"]==RUN and job["run_attempt"]==1 and job["head_sha"]==HEAD
            and job["name"]=="build" and job["status"]=="completed" and job["conclusion"]=="success","producer job")
    for name in ("Exact parent and isolated additions","Strict cumulative apply and exact source boundary",
            "Run actual native and PE source-extracted controls","Configure exact WOW64 diagnostic candidate",
            "Sole full Wine build","Install and seal candidate (unverified seek runtime)",
            "Upload exact candidate only (not release)","Fresh PE32 and PE64 boot of the exact archive",
            "Upload bounded source and boot evidence"):
        one(job,name)
    require(not any(s["conclusion"]=="failure" for s in job["steps"]),"failed producer step")
def verify_artifact(a,pin,kind,now=None):
    now=now or dt.datetime.now(dt.timezone.utc);w=a["workflow_run"]
    prefix="wine68-read-idle-candidate" if kind=="candidate" else "wine68-read-idle-build-evidence"
    require(a["id"]==pin["id"] and a["name"]==f"{prefix}-{HEAD}-1" and a["digest"]=="sha256:"+pin["sha256"]
            and a["size_in_bytes"]==pin["bytes"] and a["expired"] is False and a["expires_at"]==pin["expires"]
            and dt.datetime.fromisoformat(pin["expires"].replace("Z","+00:00"))>now+dt.timedelta(minutes=15)
            and w["id"]==RUN and w["repository_id"]==REPO_ID and w["head_repository_id"]==REPO_ID
            and w["head_branch"]==BRANCH and w["head_sha"]==HEAD,"artifact "+kind)
def verify_zip(p,pin):
    require(p.stat().st_size==pin["bytes"] and sha(p)==pin["sha256"],"outer ZIP bytes/hash")
def members(z,names):
    infos=z.infolist()
    require(len(infos)==len(names) and {x.filename for x in infos}==set(names),"exact ZIP inventory")
    for x in infos:
        mode=(x.external_attr>>16)&0o170000
        require(not x.is_dir() and mode in (0,stat.S_IFREG) and not x.flag_bits&1 and
                0<x.file_size<=(650_000_000 if x.filename==ARCHIVE else 262144),"ZIP member type/size")
    return infos
def extract_candidate(path,package,c):
    verify_zip(path,c["candidate"])
    with zipfile.ZipFile(path) as z:
        infos=members(z,{"BUILD-INFO.txt","SHA256SUMS",ARCHIVE})
        require(z.read("BUILD-INFO.txt")==INFO and z.read("SHA256SUMS")==sums(c),"candidate manifest bytes")
        package.mkdir(mode=0o700)
        for x in infos:
            with z.open(x) as src,(package/x.filename).open("xb") as dst:shutil.copyfileobj(src,dst,1024*1024)
    verify_package(package,c)
def verify_package(package,c):
    require({p.name for p in package.iterdir()}=={"BUILD-INFO.txt","SHA256SUMS",ARCHIVE}
            and all(p.is_file() and not p.is_symlink() for p in package.iterdir()),"candidate directory inventory")
    require((package/"BUILD-INFO.txt").read_bytes()==INFO and (package/"SHA256SUMS").read_bytes()==sums(c)
            and 0<(package/ARCHIVE).stat().st_size<=650_000_000 and sha(package/ARCHIVE)==c["inner_sha256"],"inner archive and manifests")
def verify_evidence(path,c):
    verify_zip(path,c["evidence"])
    with zipfile.ZipFile(path) as z:
        members(z,EVIDENCE_NAMES)
        require(z.read("build-evidence/BUILD-INFO.txt")==INFO and z.read("build-evidence/SHA256SUMS")==sums(c)
                and z.read("boot/tested-SHA256SUMS")==sums(c),"producer exact inner receipt")
        require(b"106 patchsets, 658 files" in z.read("build-evidence/apply-check.log") and
                b"106 patchsets, 658 files" in z.read("build-evidence/apply.log"),"strict cumulative receipt")
        require(json.loads(z.read("build-evidence/fixture.json"))["sha256"]==FIXTURE,"producer exact fixture")
        model=z.read("build-evidence/read-idle-model.log")
        for marker in (b"libavformat 60.16.100",b"packet pts=158400 dts=147600 pos=16920 size=146 key=0",
                b"packet pts=147600 dts=144000 pos=16356 size=455 key=1",b"no callback reads",
                b"PE source statements: lock, read/retry generation, overlap, publication, EOF and fallback controls PASS"):
            require(marker in model,"producer source model")
        summary=z.read("boot/boot-step.log").splitlines()
        for bits in (32,64):
            require(z.read(f"boot/pe{bits}.log").splitlines().count(f"wow64-probe-ok:{bits}".encode())==1
                    and summary.count(f"PASS PE{bits} (fresh prefix)".encode())==1,"producer boot")
def api(endpoint,path,timeout):
    with path.open("xb") as f:
        sp.run(["gh","api","--hostname","github.com",f"repos/{REPO}/{endpoint}"],stdout=f,check=True,timeout=timeout)
def load(work,n):return json.loads((work/(n+".json")).read_text())
def check_metadata(work,c):
    verify_producer(*(load(work,n) for n in ("run","commit","job")),c)
    for k in ("candidate","evidence"):verify_artifact(load(work,k),c[k],k)
def fetch(cfg,work,package):
    context();c=config(cfg);work.mkdir(mode=0o700)
    for n,e in (("run",f"actions/runs/{RUN}"),("commit",f"git/commits/{HEAD}"),("job",f"actions/jobs/{c['job']}"),
                ("candidate",f"actions/artifacts/{c['candidate']['id']}"),("evidence",f"actions/artifacts/{c['evidence']['id']}")):
        api(e,work/(n+".json"),30)
    check_metadata(work,c)
    api(f"actions/artifacts/{c['evidence']['id']}/zip",work/"evidence.zip",90);verify_evidence(work/"evidence.zip",c)
    api(f"actions/artifacts/{c['candidate']['id']}/zip",work/"candidate.zip",240)
    extract_candidate(work/"candidate.zip",package,c)
def verify_replay(cfg,work,package,boot,out):
    context();c=config(cfg);check_metadata(work,c);verify_evidence(work/"evidence.zip",c);verify_package(package,c)
    require((boot/"tested-SHA256SUMS").read_bytes()==sums(c),"fresh boot inner receipt")
    summary=(boot/"boot-step.log").read_bytes().splitlines()
    for bits in (32,64):
        require((boot/f"pe{bits}.log").read_bytes().splitlines().count(f"wow64-probe-ok:{bits}".encode())==1 and
                summary.count(f"PASS PE{bits} (fresh prefix)".encode())==1,"fresh same-archive boot")
    for n in ("run","commit","job","candidate","evidence"):
        shutil.copyfile(work/(n+".json"),out/("producer-"+n+".json"))
    shutil.copyfile(package/"BUILD-INFO.txt",out/"BUILD-INFO.txt");shutil.copyfile(package/"SHA256SUMS",out/"SHA256SUMS")
    shutil.copyfile(work/"evidence.zip",out/"producer-evidence.zip")
    (out/"archive-seal.json").write_text(json.dumps(dict(producer_head=HEAD,producer_tree=TREE,
        producer_run=RUN,artifact=c["candidate"],inner_sha256=c["inner_sha256"],patch_tree=PATCH_TREE,
        consumer=os.environ["GITHUB_SHA"],consumer_run=os.environ["GITHUB_RUN_ID"],fresh_boot="PE32 PE64"),indent=2)+"\n")
if __name__=="__main__":
    mode=sys.argv[1];paths=list(map(Path,sys.argv[2:]))
    if mode=="fetch":fetch(*paths)
    elif mode=="verify":verify_replay(*paths)
    else:raise ValueError("unknown action")
