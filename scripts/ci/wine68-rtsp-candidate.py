#!/usr/bin/env python3
"""Exact same-run GitHub artifact and boot seal for isolated RTSP runtime."""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

REPO="CaskPort/wine"
REPO_ID=1389904798
BRANCH="dot/diag-wine68-rtsp-stacked"
WORKFLOW=".github/workflows/wine68-rtsp-live-build.yml"
PATCH_TREE="a46bb4187d83ca24c8ecc119c31c3ab651435183"
SERIES_SHA="4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3"
ARCHIVE="wine-wow64.tar.zst"
MEMBERS={"BUILD-INFO.txt","SHA256SUMS",ARCHIVE}
OBS="24b97b6ac9629e4f218c98b06f08391c88792eb4"

def require(ok,msg):
    if not ok:raise ValueError("RTSP_SEAL: "+msg)

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def context():
    env=os.environ
    require(env["GITHUB_REPOSITORY"]==REPO and env["GITHUB_REPOSITORY_ID"]==str(REPO_ID)
            and env["GITHUB_REF"]=="refs/heads/"+BRANCH and env["GITHUB_EVENT_NAME"]=="push"
            and env["GITHUB_RUN_ATTEMPT"]=="1" and env["RUNNER_ENVIRONMENT"]=="github-hosted"
            and env["GITHUB_WORKFLOW_REF"]==REPO+"/"+WORKFLOW+"@refs/heads/"+BRANCH
            and re.fullmatch(r"[0-9a-f]{40}",env["GITHUB_SHA"])
            and re.fullmatch(r"[1-9][0-9]*",env["GITHUB_RUN_ID"]),"runner/source scope")
    return env["GITHUB_SHA"],int(env["GITHUB_RUN_ID"])

def verify_package(p,head,run):
    require({x.name for x in p.iterdir()}==MEMBERS
            and all(x.is_file() and not x.is_symlink() for x in p.iterdir()),"exact regular members")
    sumi=(p/"SHA256SUMS").read_bytes()
    m=re.fullmatch(rb"([0-9a-f]{64})  wine-wow64\.tar\.zst\n",sumi)
    require(m and 0<(p/ARCHIVE).stat().st_size<=600_000_000,"inner manifest/size")
    info=(p/"BUILD-INFO.txt").read_bytes()
    expected=(f"source_sha={head}\nsource_ref=refs/heads/{BRANCH}\nrepository={REPO}\n"
              f"workflow={REPO}/{WORKFLOW}@refs/heads/{BRANCH}\nrun_id={run}\nrun_attempt=1\n"
              f"patch_tree_sha={PATCH_TREE}\nseries_sha256={SERIES_SHA}\nruntime_gate=not_run\n").encode()
    require(info==expected,"exact build-info")
    digest=m[1].decode()
    require(sha(p/ARCHIVE)==digest,"inner digest")
    return dict(inner=digest,size=(p/ARCHIVE).stat().st_size)

def verify_metadata(a,aid,digest,head,run):
    w=a["workflow_run"]
    require(a["id"]==aid and a["name"]==f"wow64-candidate-{head}-1"
            and a["digest"]=="sha256:"+digest and a["expired"] is False
            and 0<a["size_in_bytes"]<=600_100_000
            and w["id"]==run and w["repository_id"]==REPO_ID and w["head_repository_id"]==REPO_ID
            and w["head_branch"]==BRANCH and w["head_sha"]==head,"artifact identity")

def verify_pair(a,b,head,run):
    av=verify_package(a,head,run);bv=verify_package(b,head,run)
    require(av==bv and (a/"BUILD-INFO.txt").read_bytes()==(b/"BUILD-INFO.txt").read_bytes()
            and (a/"SHA256SUMS").read_bytes()==(b/"SHA256SUMS").read_bytes(),"original/download exact")
    return bv

def extract_candidate(zpath,original,download,metadata,digest):
    require(zpath.stat().st_size==metadata["size_in_bytes"] and sha(zpath)==digest,"ZIP digest")
    with zipfile.ZipFile(zpath) as z:
        members=z.infolist()
        require(len(members)==len(MEMBERS) and {x.filename for x in members}==MEMBERS,"ZIP exact members")
        for m in members:
            mode=(m.external_attr>>16)&0o170000
            require(not m.is_dir() and mode in (0,stat.S_IFREG) and not m.flag_bits&1
                    and m.file_size==(original/m.filename).stat().st_size,"ZIP member type/size")
        download.mkdir(mode=0o700)
        for m in members:
            with z.open(m) as src,(download/m.filename).open("xb") as dst:shutil.copyfileobj(src,dst,1024*1024)

def api(endpoint,path,timeout):
    with path.open("xb") as f:
        subprocess.run(["gh","api","--hostname","github.com",f"repos/{REPO}/{endpoint}"],
                       stdout=f,check=True,timeout=timeout)

def fetch(original,download,provenance,aid_raw,digest_raw):
    head,run=context()
    require(re.fullmatch(r"[1-9][0-9]*",aid_raw),"upload artifact id")
    require(re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}",digest_raw),"upload artifact digest")
    aid=int(aid_raw);digest=digest_raw.removeprefix("sha256:")
    verify_package(original,head,run)
    provenance.mkdir(mode=0o700)
    api(f"actions/artifacts/{aid}",provenance/"artifact.json",30)
    a=json.loads((provenance/"artifact.json").read_text())
    verify_metadata(a,aid,digest,head,run)
    api(f"actions/artifacts/{aid}/zip",provenance/"candidate.zip",180)
    extract_candidate(provenance/"candidate.zip",original,download,a,digest)
    seal=verify_pair(original,download,head,run)|dict(artifact=aid,zip=digest,source=head,run=run)
    (provenance/"verified.json").write_text(json.dumps(seal,indent=2))
    (provenance/"candidate.zip").unlink() # original and verified download suffice
    print("RTSP_SAME_RUN_ARCHIVE_SEAL",head,aid,seal["inner"])

def verify_boot(original,download,boot,provenance,evidence):
    head,run=context()
    seal=verify_pair(original,download,head,run)
    prior=json.loads((provenance/"verified.json").read_text())
    a=json.loads((provenance/"artifact.json").read_text())
    require(prior["inner"]==seal["inner"] and prior["size"]==seal["size"] and prior["source"]==head
            and prior["run"]==run,"prior archive proof")
    verify_metadata(a,prior["artifact"],prior["zip"],head,run)
    require((boot/"tested-SHA256SUMS").read_bytes()==(download/"SHA256SUMS").read_bytes(),"boot manifest")
    for n in (32,64):
        require((boot/f"pe{n}.log").read_text().splitlines().count(f"wow64-probe-ok:{n}")==1
                and (boot/"boot-step.log").read_text().splitlines().count(f"PASS PE{n} (fresh prefix)")==1,
                f"boot PE{n}")
    for name in ("BUILD-INFO.txt","SHA256SUMS"):shutil.copyfile(download/name,evidence/name)
    shutil.copyfile(provenance/"artifact.json",evidence/"artifact.json")
    (evidence/"archive-seal.json").write_text(json.dumps(prior|dict(boot="PE32 PE64",observer=OBS),indent=2))
    print("RTSP_BOOT_SEAL",head,seal["inner"])

if __name__=="__main__":
    if len(sys.argv)==7 and sys.argv[1]=="fetch":
        fetch(*map(Path,sys.argv[2:5]),*sys.argv[5:])
    elif len(sys.argv)==7 and sys.argv[1]=="verify-boot":
        verify_boot(*map(Path,sys.argv[2:]))
    else:raise SystemExit("fetch ORIGINAL DOWNLOAD PROVENANCE ARTIFACT_ID DIGEST | verify-boot ORIGINAL DOWNLOAD BOOT PROVENANCE EVIDENCE")
