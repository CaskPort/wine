"""Seal the already-tested push producer for the SDL archive-only replay."""
import hashlib, json, os, re, shutil, stat, sys, zipfile
from pathlib import Path
from importlib.util import spec_from_file_location, module_from_spec

REPO="CaskPort/wine"; RID=1389904798; RUN=51630307158; WID=467110599
HEAD="1e32350341d72d95cfe0eae9c074a612bc86b9b9"
TREE="a80f39b5a7ad488baf69ef44944bb4a66811fb94"
SERIES="4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3"
BRANCH="dot/diag-wine68-wayland-unlock"; REF="refs/heads/"+BRANCH
CONSUMER="refs/heads/dot/diag-wine68-audio-resample"
WP=".github/workflows/wine68-wayland-unlock.yml"
INNER="3edb9db165971f7ce73c1e3081e9d9ff5919b25fe40cc24a5784a9e828b8ffe7"
ARCHIVE="wine-wow64.tar.zst"; INNER_BYTES=521900982
WAYLAND_SO="deb7fd4a27069fc212c909ba25c1c3a91889454073af15c6d28642a812f548ec"
WINE="a1572525674dc8cf119cbb10c959ae0886bdd59bc81af410da5781526c90d15a"
SERVER="40ca9adb58616ab30988735264ce5cfa53ed583778060f12b950432db93d27f1"
AIDS={"candidate":17789856294,"build":17789122618,"pe32":17789777206,"pe64":17789386751}
SIZES={"candidate":521901877,"build":5553,"pe32":103381,"pe64":90895}
DIGESTS={"candidate":"ca6281c6246f7a107c3ff09692b779fea3f342d91e3f03649715a1374e543b07",
         "build":"db127e8daaa5180ca5c6b9a9bcfad00fdd10c435e7aea0bb322e86caa7c59971",
         "pe32":"ac929f65e9a7062bf79e25863e9555afa63123182a21ca11080b055b8d566ad3",
         "pe64":"40b37b13778fe18f476f6722e9a35f34216a07b20ba40a25bd577286e0e1d0df"}
NAMES={k:f"wine68-wayland-unlock-{k}-{HEAD}"+("-1" if k=="candidate" else "") for k in AIDS}
EXPIRES={"candidate":"2026-12-31T17:51:24Z","build":"2026-12-31T17:51:32Z",
         "pe32":"2026-12-31T17:53:50Z","pe64":"2026-12-31T17:53:53Z"}
INFO=(f"source_sha={HEAD}\nsource_ref={REF}\nrepository={REPO}\nworkflow={REPO}/{WP}@{REF}\n"
      f"run_id={RUN}\nrun_attempt=1\npatch_tree_sha={TREE}\nseries_sha256={SERIES}\nruntime_gate=not_run\n").encode()
SUMS=f"{INNER}  {ARCHIVE}\n".encode()
def req(ok,label):
    if not ok: raise ValueError("SDL_SEAL: "+label)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def run_verify(run,jobs):
    req(run["id"]==RUN and run["workflow_id"]==WID and run["head_sha"]==HEAD and run["head_branch"]==BRANCH
        and run["event"]=="push" and run["run_attempt"]==1 and run["path"]==WP
        and run["repository"]["id"]==run["head_repository"]["id"]==RID
        and run["status"]=="completed" and run["conclusion"]=="failure","exact producer run (mouse red)")
    by={j["id"]:j for j in jobs["jobs"]}
    req(len(by)==len(jobs["jobs"])==3 and jobs["total_count"]==3,"three producer jobs")
    for ident,name,conclusion,needed in (
        (159587679603,"build","success",{"Require exact parent, source scope and fixture hashes":"success","Strict apply and exact source-contract regression":"success","Build":"success","Package WOW64 candidate (M1a, not a release)":"success","Upload sole unverified candidate":"success","Upload build evidence":"success"}),
        (159614014060,"wayland (32)","failure",{"Verify exact same-run artifact and manifest":"success","Real native Wayland startup and known fault/wait controls":"success","Twenty-three independent seat mouse and OLE cases after startup":"failure"}),
        (159614014132,"wayland (64)","failure",{"Verify exact same-run artifact and manifest":"success","Real native Wayland startup and known fault/wait controls":"success","Twenty-three independent seat mouse and OLE cases after startup":"failure"})):
        j=by[ident]
        req(j["name"]==name and j["head_sha"]==HEAD and j["run_id"]==RUN and j["run_attempt"]==1
            and j["status"]=="completed" and j["conclusion"]==conclusion,"producer job "+name)
        for label,result in needed.items():
            s=[x for x in j["steps"] if x["name"]==label]
            req(len(s)==1 and s[0]["status"]=="completed" and s[0]["conclusion"]==result,"producer step "+label)
def commit_verify(commit):
    req(commit["sha"]==HEAD and commit["tree"]["sha"]=="eecc4c276b61a0f46da51d1b03cb61a77989f6c6"
        and [p["sha"] for p in commit["parents"]]==["a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b"],"exact producer commit/tree/parent")
def artifact_verify(k,meta,p):
    work=meta["workflow_run"]
    req(meta["id"]==AIDS[k] and meta["name"]==NAMES[k] and meta["digest"]=="sha256:"+DIGESTS[k]
        and meta["expired"] is False and meta["expires_at"]==EXPIRES[k]
        and work["id"]==RUN and work["head_sha"]==HEAD and work["head_branch"]==BRANCH
        and work["repository_id"]==work["head_repository_id"]==RID,"artifact metadata "+k)
    req(meta["size_in_bytes"]==SIZES[k] and p.stat().st_size==SIZES[k] and sha(p)==DIGESTS[k],"archive bytes "+k)
def entries(z,kind):
    es=z.infolist()
    req(len({x.filename for x in es})==len(es) and len(es)<=32,"unique bounded ZIP members "+kind)
    for x in es:
        req(not x.is_dir() and ((x.external_attr>>16)&0o170000) in (0,stat.S_IFREG)
            and not x.flag_bits&1 and 0<x.file_size<=(INNER_BYTES if kind=="candidate" else 2*1024**2),"regular bounded archive "+kind)
    return {x.filename:x for x in es}
def raw_hash(raw,ending,value):
    rows=raw.decode().splitlines()
    match=[r.split(maxsplit=1) for r in rows if r.endswith(ending)]
    req(len(match)==1 and match[0][0]==value,"same tested image "+ending)
def read_evidence(paths,oracle):
    fixed=dict(head=HEAD,run=RUN,id=AIDS["candidate"],outer=DIGESTS["candidate"],inner=INNER,patch_tree=TREE,series=SERIES)
    with zipfile.ZipFile(paths["build"]) as z:
        entries(z,"build")
        req(z.read("BUILD-INFO.txt")==INFO and z.read("SHA256SUMS")==SUMS,"build manifest")
        raw_hash(z.read("winewayland.sha256"),"/winewayland.so",WAYLAND_SO)
        req(z.read("test-unlock.log").decode().splitlines()==[f"{s} exit 0 expected 0" for s in ("missing","pending","visible-focus","output","null")],"callback source checks")
    result={}
    for abi in (32,64):
        with zipfile.ZipFile(paths[f"pe{abi}"]) as z:
            entries(z,f"pe{abi}")
            req(z.read("BUILD-INFO.txt")==INFO and z.read("SHA256SUMS")==SUMS and json.loads(z.read("archive-seal.json"))==fixed,"runtime same build")
            raw_hash(z.read("winewayland.sha256"),"/winewayland.so",WAYLAND_SO)
            raw_hash(z.read("startup/tested.sha256"),"/bin/wine",WINE)
            raw_hash(z.read("startup/tested.sha256"),"/bin/wineserver",SERVER)
            r=json.loads(z.read("startup/results.json"))
            req(set(r)=={f"pe{abi}-wait",f"pe{abi}-fault",f"observer{abi}"},"exact startup cases")
            for mode in ("wait","fault"):
                n=f"pe{abi}-{mode}"
                x=r[n]
                req(x==dict(case=n,mapped=False,drained=True,rc=0,**{"pass":True}),"recorded control "+n)
                req(oracle.control(z.read(f"startup/{n}.stdout").decode(),z.read(f"startup/{n}.stderr").decode(),x["rc"],abi,mode),"raw control "+n)
            n=f"observer{abi}"
            x=r[n]
            req(x["case"]==n and x["mapped"] is True and x["drained"] is True and x["rc"]==0
                and x["state"]=="PUMP_ALIVE" and x["status"]=="00000001"
                and x["xdg_rect"]==dict(x=390,y=230,width=500,height=340),"recorded startup "+n)
            o=oracle.observed(z.read(f"startup/{n}.stdout").decode(),z.read(f"startup/{n}.stderr").decode(),x["rc"],x["mapped"],abi)
            req(o==dict(state="PUMP_ALIVE",tid=x["tid"],status="00000001"),"raw startup "+n)
            result[str(abi)]=o
    return result
def package_verify(p,out):
    with zipfile.ZipFile(p) as z:
        es=entries(z,"candidate")
        req(set(es)=={"BUILD-INFO.txt","SHA256SUMS",ARCHIVE} and es[ARCHIVE].file_size==INNER_BYTES,"candidate members")
        req(z.read("BUILD-INFO.txt")==INFO and z.read("SHA256SUMS")==SUMS,"candidate manifest")
        out.mkdir(mode=0o700)
        with z.open(ARCHIVE) as src,(out/ARCHIVE).open("xb") as dst:shutil.copyfileobj(src,dst,1024*1024)
    req((out/ARCHIVE).stat().st_size==INNER_BYTES and sha(out/ARCHIVE)==INNER,"inner candidate hash")
def main():
    req(len(sys.argv)==5,"usage: seal.py META DOWNLOAD PACKAGE EVIDENCE")
    e=os.environ
    req(e["GITHUB_REPOSITORY"]==REPO and e["GITHUB_REPOSITORY_ID"]==str(RID) and e["GITHUB_REF"]==CONSUMER
        and e["GITHUB_ACTIONS"]=="true" and e["RUNNER_ENVIRONMENT"]=="github-hosted"
        and e["GITHUB_EVENT_NAME"]=="push" and e["GITHUB_RUN_ATTEMPT"]=="1","consumer context")
    meta,download,package,out=map(Path,sys.argv[1:])
    print("SDL_SEAL phase=producer-commit",flush=True)
    commit_verify(json.loads((meta/"commit.json").read_text()))
    print("SDL_SEAL phase=producer-run-and-jobs",flush=True)
    run_verify(json.loads((meta/"run.json").read_text()),json.loads((meta/"jobs.json").read_text()))
    paths={k:download/(str(v)+".zip") for k,v in AIDS.items()}
    for k,p in paths.items():
        print("SDL_SEAL phase=artifact-"+k,flush=True)
        artifact_verify(k,json.loads((meta/(str(AIDS[k])+".json")).read_text()),p)
    op=Path(__file__).resolve().parent/"startup_oracle.py"
    spec=spec_from_file_location("unlock_oracle",op);oracle=module_from_spec(spec);spec.loader.exec_module(oracle)
    print("SDL_SEAL phase=raw-both-abi-startup",flush=True)
    results=read_evidence(paths,oracle)
    print("SDL_SEAL phase=inner-package",flush=True)
    package_verify(paths["candidate"],package)
    (out/"seal.json").write_text(json.dumps(dict(producer_head=HEAD,producer_run=RUN,candidate_id=AIDS["candidate"],
        outer=DIGESTS["candidate"],inner=INNER,patch_tree=TREE,wayland_so=WAYLAND_SO,producer_startup=results),indent=2)+"\n")
    print("SDL_EXACT_ARCHIVE_AND_RAW_STARTUP_SEALED",INNER)
if __name__=="__main__":main()
