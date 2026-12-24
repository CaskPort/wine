#!/usr/bin/env python3
"""Bound the combined #68 consumer to one independently verified stacked RTSP push candidate."""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess as sp
import sys
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO="CaskPort/wine"
REPO_ID=1389904798
RUN=51627833790
JOB=159579438042
WORKFLOW=467029303
HEAD="bbb98d6b200786e751e50a7730db67e606febfba"
HEAD_TREE="ad9cde2c6eb1f1ca8787a067bb389a95dc849b71"
PARENT="a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b"
PARENT_TREE="fb87cbc7f0ff8e50307f08c0f3b945d407866797"
BRANCH="dot/diag-wine68-rtsp-stacked"
PATCH_TREE="a46bb4187d83ca24c8ecc119c31c3ab651435183"
SERIES_SHA="4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3"
CONSUMER="dot/diag-wine68-rtsp-timeout-phase"
ARCHIVE="wine-wow64.tar.zst"
MEMBERS={"BUILD-INFO.txt","SHA256SUMS",ARCHIVE}
BOOT_MEMBERS={"boot-step.log":30000,"pe32.log":8192,"pe64.log":8192,"tested-SHA256SUMS":128}
PRODUCER_PATH=".github/workflows/wine68-rtsp-live-build.yml"
INFO=(f"source_sha={HEAD}\nsource_ref=refs/heads/{BRANCH}\nrepository={REPO}\n"
      f"workflow={REPO}/{PRODUCER_PATH}@refs/heads/{BRANCH}\nrun_id={RUN}\nrun_attempt=1\n"
      f"patch_tree_sha={PATCH_TREE}\nseries_sha256={SERIES_SHA}\nruntime_gate=not_run\n").encode()
BUILD_STEPS=("Checkout","Require exact",
 "Run PR tool fixture tests","Install build dependencies","Apply all patchsets",
 "Regenerate protocol headers (same as GE prep; autoreconf omitted: breaks top-level Makefile generation)",
 "Restore compiler cache","Configure (WOW64)","Build","Package WOW64 candidate (M1a, not a release)",
 "Upload unverified WOW64 candidate","Compiler cache stats","Save compiler cache",
 "Install the original local-only RTSP fixture dependencies","Checkout exact independently proven",
 "Verify finite/live startup and same-flow stall/recovery independently","Preserve sealed and filtered evidence only")
DOWNLOAD="Download and verify the current exact package by upload ID and digest"
BOOT_STEPS=("Smoke PE32 and PE64 on the verified same-run package","Upload WOW64 boot evidence")

def require(ok,msg):
    if not ok:raise ValueError("COMBINED_SEAL: "+msg)

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def hashtext(b):return hashlib.sha256(b).hexdigest()

def hex64(s):return isinstance(s,str) and re.fullmatch(r"[0-9a-f]{64}",s) is not None

def sums(c):return f"{c['inner_sha256']}  {ARCHIVE}\n".encode()

def config(path):
    c=json.loads(path.read_text())
    require(set(c)=={"candidate","boot","inner_bytes","inner_sha256","build_info_sha256","sums_sha256","producer_mode"},"config schema")
    require(c["producer_mode"]=="success","producer mode")
    require(type(c["inner_bytes"]) is int and 0<c["inner_bytes"]<=600_000_000
            and all(hex64(c[k]) for k in ("inner_sha256","build_info_sha256","sums_sha256")),"root-pinned inner values")
    require(hashtext(INFO)==c["build_info_sha256"] and hashtext(sums(c))==c["sums_sha256"],"root-pinned manifest bytes")
    for k in ("candidate","boot"):
        a=c[k]
        require(isinstance(a,dict) and set(a)=={"id","bytes","sha256","expires"}
                and type(a["id"]) is int and a["id"]>0 and type(a["bytes"]) is int
                and 0<a["bytes"]<=(600_100_000 if k=="candidate" else 250_000)
                and hex64(a["sha256"]) and isinstance(a["expires"],str)
                and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z",a["expires"]),"root-pinned "+k+" values")
    return c

def context():
    e=os.environ
    require(e["GITHUB_REPOSITORY"]==REPO and e["GITHUB_REPOSITORY_ID"]==str(REPO_ID)
            and e["GITHUB_REF"]=="refs/heads/"+CONSUMER and e["RUNNER_ENVIRONMENT"]=="github-hosted"
            and e["GITHUB_EVENT_NAME"]=="push" and e["GITHUB_RUN_ATTEMPT"]=="1","consumer scope")

def one(job,name,status):
    found=[s for s in job["steps"] if s["name"]==name]
    require(len(found)==1 and found[0]["status"]=="completed" and found[0]["conclusion"]==status,
            "producer step "+name)

def verify_producer(run,head,parent,job,c):
    require(c["producer_mode"]=="success","stacked producer must succeed")
    require(run["id"]==RUN and run["head_sha"]==HEAD and run["head_branch"]==BRANCH and run["run_attempt"]==1
            and run["repository"]["id"]==REPO_ID and run["head_repository"]["id"]==REPO_ID
            and run["event"]=="push" and run["path"]==PRODUCER_PATH
            and run["workflow_id"]==WORKFLOW and run["status"]=="completed" and run["conclusion"]=="success",
            "exact stacked push producer run")
    require(head["sha"]==HEAD and head["tree"]["sha"]==HEAD_TREE
            and [p["sha"] for p in head["parents"]]==[PARENT],"exact producer head/tree/parent")
    require(parent["sha"]==PARENT and parent["tree"]["sha"]==PARENT_TREE,"exact combined parent tree")
    require(job["id"]==JOB and job["run_id"]==RUN and job["run_attempt"]==1 and job["head_sha"]==HEAD
            and job["name"]=="WOW64 build (i386,x86_64)" and job["status"]=="completed"
            and job["conclusion"]=="success","exact stacked producer job")
    for name in (*BUILD_STEPS,DOWNLOAD,*BOOT_STEPS):one(job,name,"success")
    require(not any(s["conclusion"]=="failure" for s in job["steps"]),"no failed producer step")

def verify_artifact(a,pin,kind,now=None):
    now=now or datetime.now(timezone.utc)
    w=a["workflow_run"]
    name=f"wow64-{'candidate' if kind=='candidate' else 'boot-log'}-{HEAD}-1"
    require(a["id"]==pin["id"] and a["name"]==name and a["digest"]=="sha256:"+pin["sha256"]
            and a["size_in_bytes"]==pin["bytes"] and a["expired"] is False and a["expires_at"]==pin["expires"]
            and datetime.fromisoformat(pin["expires"].replace("Z","+00:00"))>now+timedelta(minutes=15)
            and w["id"]==RUN and w["repository_id"]==REPO_ID and w["head_repository_id"]==REPO_ID
            and w["head_branch"]==BRANCH and w["head_sha"]==HEAD,"official artifact "+kind)

def verify_package(p,c):
    require({x.name for x in p.iterdir()}==MEMBERS
            and all(x.is_file() and not x.is_symlink() for x in p.iterdir()),"package members")
    require((p/"BUILD-INFO.txt").read_bytes()==INFO and sha(p/"BUILD-INFO.txt")==c["build_info_sha256"]
            and (p/"SHA256SUMS").read_bytes()==sums(c) and sha(p/"SHA256SUMS")==c["sums_sha256"],"manifest bytes")
    require((p/ARCHIVE).stat().st_size==c["inner_bytes"] and sha(p/ARCHIVE)==c["inner_sha256"],"inner size/sha")

def members(z,limits,exact):
    infos=z.infolist()
    require(len(infos)==len(limits) and {x.filename for x in infos}==set(limits),"ZIP exact members")
    for x in infos:
        mode=(x.external_attr>>16)&0o170000
        require(not x.is_dir() and mode in (0,stat.S_IFREG) and not x.flag_bits&1
                and (x.file_size==limits[x.filename] if exact else 0<x.file_size<=limits[x.filename]),
                "ZIP member type/size: "+x.filename)
    return infos

def verify_zip(path,pin):
    require(path.stat().st_size==pin["bytes"] and sha(path)==pin["sha256"],"ZIP bytes/hash")

def extract_candidate(path,package,c):
    verify_zip(path,c["candidate"])
    with zipfile.ZipFile(path) as z:
        infos=members(z,{"BUILD-INFO.txt":len(INFO),"SHA256SUMS":len(sums(c)),ARCHIVE:c["inner_bytes"]},True)
        require(z.read("BUILD-INFO.txt")==INFO and z.read("SHA256SUMS")==sums(c),"ZIP manifest")
        package.mkdir(mode=0o700)
        for x in infos:
            with z.open(x) as src,(package/x.filename).open("xb") as dst:
                shutil.copyfileobj(src,dst,1024*1024)
    verify_package(package,c)

def verify_original_boot(path,c):
    verify_zip(path,c["boot"])
    with zipfile.ZipFile(path) as z:
        members(z,BOOT_MEMBERS,False)
        require(z.read("tested-SHA256SUMS")==sums(c),"original boot exact inner")
        summary=z.read("boot-step.log").splitlines()
        for bits in (32,64):
            require(z.read(f"pe{bits}.log").splitlines().count(f"wow64-probe-ok:{bits}".encode())==1
                    and summary.count(f"PASS PE{bits} (fresh prefix)".encode())==1,"original PE boot")

def api(endpoint,path,timeout):
    with path.open("xb") as f:
        sp.run(["gh","api","--hostname","github.com",f"repos/{REPO}/{endpoint}"],
               stdout=f,check=True,timeout=timeout)

def load(work,n):
    return json.loads((work/f"{n}.json").read_text())

def check_metadata(work,c):
    verify_producer(*(load(work,n) for n in ("run","head","parent","job")),c)
    verify_artifact(load(work,"candidate"),c["candidate"],"candidate")
    verify_artifact(load(work,"boot"),c["boot"],"boot")

def fetch(cfg,work,package):
    context();c=config(cfg);work.mkdir(mode=0o700)
    for n,e in (("run",f"actions/runs/{RUN}"),("head",f"git/commits/{HEAD}"),("parent",f"git/commits/{PARENT}"),
                ("job",f"actions/jobs/{JOB}"),("candidate",f"actions/artifacts/{c['candidate']['id']}")):
        api(e,work/f"{n}.json",30)
    api(f"actions/artifacts/{c['boot']['id']}",work/"boot.json",30)
    check_metadata(work,c)
    api(f"actions/artifacts/{c['candidate']['id']}/zip",work/"candidate.zip",180)
    extract_candidate(work/"candidate.zip",package,c)
    api(f"actions/artifacts/{c['boot']['id']}/zip",work/"boot.zip",30)
    verify_original_boot(work/"boot.zip",c)
    (work/"verified.json").write_text(json.dumps(dict(source=HEAD,head=HEAD,run=RUN,
       artifact=c["candidate"]["id"],zip=c["candidate"]["sha256"],inner=c["inner_sha256"],size=c["inner_bytes"],
       producer_mode=c["producer_mode"],original_boot=c["boot"],producer_config_sha256=sha(cfg)),indent=2))
    (work/"candidate.zip").unlink()
    print("COMBINED_PRODUCER_ARCHIVE_SEAL_PASS",HEAD,c["candidate"]["id"],c["inner_sha256"])

def verify_replay(cfg,work,package,boot,evidence):
    context();c=config(cfg);check_metadata(work,c);verify_package(package,c)
    prior=load(work,"verified")
    require(prior["source"]==HEAD and prior["head"]==HEAD and prior["run"]==RUN
            and prior["artifact"]==c["candidate"]["id"] and prior["zip"]==c["candidate"]["sha256"]
            and prior["inner"]==c["inner_sha256"] and prior["size"]==c["inner_bytes"]
            and prior["producer_config_sha256"]==sha(cfg),"prior archive proof")
    verify_original_boot(work/"boot.zip",c)
    require((boot/"tested-SHA256SUMS").read_bytes()==sums(c),"fresh boot exact inner")
    for bits in (32,64):
        require((boot/f"pe{bits}.log").read_text().splitlines().count(f"wow64-probe-ok:{bits}")==1
                and (boot/"boot-step.log").read_text().splitlines().count(f"PASS PE{bits} (fresh prefix)")==1,
                f"fresh PE{bits} boot")
    for n in ("run","head","parent","job","candidate","boot"):
        if (work/f"{n}.json").exists():shutil.copyfile(work/f"{n}.json",evidence/f"producer-{n}.json")
    for n in ("BUILD-INFO.txt","SHA256SUMS"):shutil.copyfile(package/n,evidence/n)
    (evidence/"archive-seal.json").write_text(json.dumps(prior|dict(consumer=os.environ["GITHUB_SHA"],
      consumer_run=os.environ["GITHUB_RUN_ID"],fresh_boot="PE32 PE64"),indent=2)+"\n")
    print("COMBINED_CONSUMER_BOOT_SEAL_PASS",c["inner_sha256"])

if __name__=="__main__":
    if len(sys.argv)==5 and sys.argv[1]=="fetch":
        fetch(*map(Path,sys.argv[2:]))
    elif len(sys.argv)==7 and sys.argv[1]=="verify-replay":
        verify_replay(*map(Path,sys.argv[2:]))
    else:raise SystemExit("fetch CONFIG PROVENANCE PACKAGE | verify-replay CONFIG PROVENANCE PACKAGE BOOT EVIDENCE")
