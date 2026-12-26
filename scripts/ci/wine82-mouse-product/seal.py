#!/usr/bin/env python3
"""Exact #82 archived build + both ABI boot receipt; no rebuilding or release."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import zipfile

FIXED = dict(
    schema=1,repository="CaskPort/wine",repository_id=1389904798,pr=82,
    head="1825f3ee53fd7cc9eded1bc8cfdb038dea3c2f01",
    head_branch="dot/fix-wayland-mouse-native-root-focus",
    base="e68c2e92e578c27aaa168d58a0693e8e2fa18b2b",
    base_branch="dot/fix-wayland-state-unlock",
    merge="a4bd83d872ce880461da0d3ae11720ca5f9e0f9d",
    merge_tree="a6d9d8cae37d86792ff6ef4e5856c49956573f58",
    patch_tree="2a533de77032b41ce818ed725266a5365f791165",
    series_sha256="4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3",
    run_id=51977088786,job_id=160704829091,workflow_id=400219039,run_attempt=1,
)
BRANCH="refs/heads/dot/diag-wine82-mouse-product"
ARCHIVE="wine-wow64.tar.zst"
PR_REF="refs/pull/82/merge"
WORKFLOW="CaskPort/wine/.github/workflows/build.yml@"+PR_REF
MUST_PASS=("Checkout","Run PR tool fixture tests","Apply all patchsets",
           "Regenerate protocol headers (same as GE prep; autoreconf omitted: breaks top-level Makefile generation)",
           "Configure (WOW64)","Build","Package WOW64 candidate (M1a, not a release)",
           "Upload unverified WOW64 candidate","Download the exact candidate from this workflow",
           "Smoke PE32 and PE64 in fresh prefixes (M1b, boot only)","Upload WOW64 boot evidence")

def req(ok,label):
    if not ok: raise ValueError("MOUSE82_SEAL: "+label)

def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def valid_sha(val):
    return isinstance(val,str) and re.fullmatch(r"[0-9a-f]{64}",val) is not None

def validate_pins(p):
    req(set(p)==set(FIXED)|{"inner_sha256","artifacts"},"exact pin keys")
    req(all(p[k]==v for k,v in FIXED.items()),"immutable source/run pins")
    req(valid_sha(p["inner_sha256"]),"measured inner archive checksum")
    req(isinstance(p["artifacts"],dict) and set(p["artifacts"])=={"candidate","boot"},"two artifact pins")
    for kind,expected_prefix,bound in (("candidate","wow64-candidate-",800_000_000),("boot","wow64-boot-log-",2_000_000)):
        a=p["artifacts"][kind]
        req(set(a)=={"id","name","bytes","sha256","expires_at"},"artifact pin keys "+kind)
        req(type(a["id"]) is int and a["id"]>0 and type(a["bytes"]) is int and 0<a["bytes"]<bound
            and valid_sha(a["sha256"]),"measured artifact size/digest "+kind)
        req(a["name"]==expected_prefix+p["merge"]+"-1","exact artifact name "+kind)
        expiry=dt.datetime.fromisoformat(a["expires_at"].replace("Z","+00:00"))
        req(expiry>dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=15),"artifact expiration "+kind)
    req(p["artifacts"]["candidate"]["id"]!=p["artifacts"]["boot"]["id"],"distinct artifact IDs")
    return p

def consumer_context(env,p):
    req(env["GITHUB_REPOSITORY"]==p["repository"] and env["GITHUB_REPOSITORY_ID"]==str(p["repository_id"])
        and env["GITHUB_REF"]==BRANCH and env["GITHUB_ACTIONS"]=="true"
        and env["RUNNER_ENVIRONMENT"]=="github-hosted" and env["GITHUB_EVENT_NAME"]=="push"
        and env["GITHUB_RUN_ATTEMPT"]=="1","consumer context")

def run_verify(run,job,merge,p):
    req(run["id"]==p["run_id"] and run["workflow_id"]==p["workflow_id"] and run["head_sha"]==p["head"]
        and run["head_branch"]==p["head_branch"] and run["event"]=="pull_request"
        and run["run_attempt"]==p["run_attempt"] and run["path"]==".github/workflows/build.yml"
        and run["repository"]["id"]==run["head_repository"]["id"]==p["repository_id"]
        and run["status"]=="completed" and run["conclusion"]=="success","exact successful PR run")
    # GitHub may omit historical PR associations. Exact producer run/head,
    # merge object parents/tree and package source_ref provide immutable proof.
    links=run.get("pull_requests")
    req(isinstance(links,list),"PR association type")
    if links:
        req(len([x for x in links if x["number"]==p["pr"] and x["head"]["sha"]==p["head"]
            and x["base"]["sha"]==p["base"]])==1,"present PR association must agree")
    req(merge["sha"]==p["merge"] and merge["tree"]["sha"]==p["merge_tree"]
        and [x["sha"] for x in merge["parents"]]==[p["base"],p["head"]],"exact immutable PR merge object")
    req(job["id"]==p["job_id"] and job["name"]=="WOW64 build (i386,x86_64)"
        and job["run_id"]==p["run_id"] and job["head_sha"]==p["head"]
        and job["run_attempt"]==p["run_attempt"] and job["status"]=="completed"
        and job["conclusion"]=="success","exact successful producer job")
    for label in MUST_PASS:
        rows=[x for x in job["steps"] if x["name"]==label]
        req(len(rows)==1 and rows[0]["status"]=="completed" and rows[0]["conclusion"]=="success","producer step "+label)

def artifact_verify(kind,meta,zip_path,p):
    a=p["artifacts"][kind]
    work=meta["workflow_run"]
    req(meta["id"]==a["id"] and meta["name"]==a["name"] and meta["digest"]=="sha256:"+a["sha256"]
        and meta["expired"] is False and meta["expires_at"]==a["expires_at"]
        and work["id"]==p["run_id"] and work["head_sha"]==p["head"] and work["head_branch"]==p["head_branch"]
        and work["repository_id"]==work["head_repository_id"]==p["repository_id"],"artifact metadata "+kind)
    req(meta["size_in_bytes"]==a["bytes"] and zip_path.stat().st_size==a["bytes"]
        and sha(zip_path)==a["sha256"],"outer archive bytes "+kind)

def members(z,expected):
    entries=z.infolist()
    req(len(entries)==len(expected) and {x.filename for x in entries}==set(expected),"exact archive members")
    for x in entries:
        req(not x.is_dir() and ((x.external_attr>>16)&0o170000) in (0,stat.S_IFREG)
            and not x.flag_bits&1 and 0<x.file_size<=expected[x.filename],"regular bounded member "+x.filename)
    return {x.filename:x for x in entries}

def sums(p):return f"{p['inner_sha256']}  {ARCHIVE}\n".encode()

def info(p):
    return (f"source_sha={p['merge']}\nsource_ref={PR_REF}\nrepository={p['repository']}\n"
            f"workflow={WORKFLOW}\nrun_id={p['run_id']}\nrun_attempt={p['run_attempt']}\n"
            f"patch_tree_sha={p['patch_tree']}\nseries_sha256={p['series_sha256']}\nruntime_gate=not_run\n").encode()

def boot_verify(path,p):
    with zipfile.ZipFile(path) as z:
        members(z,{"boot-step.log":30000,"pe32.log":8192,"pe64.log":8192,"tested-SHA256SUMS":128})
        req(z.read("tested-SHA256SUMS")==sums(p),"exact same archive boot receipt")
        summary=z.read("boot-step.log").splitlines()
        for abi in (32,64):
            req(summary.count(f"PASS PE{abi} (fresh prefix)".encode())==1,"fresh prefix boot "+str(abi))
            lines=z.read(f"pe{abi}.log").splitlines()
            req(lines.count(f"wow64-probe-ok:{abi}".encode())==1
                and f"wow64-probe-ok:{96-abi}".encode() not in lines,"actual PE marker "+str(abi))
        req(not any(line.startswith(b"FAIL PE") for line in summary),"no boot failure marker")

def package_verify(path,out,p):
    with zipfile.ZipFile(path) as z:
        entries=members(z,{"BUILD-INFO.txt":4096,"SHA256SUMS":128,ARCHIVE:750_000_000})
        inner_bytes=entries[ARCHIVE].file_size
        req(z.read("BUILD-INFO.txt")==info(p) and z.read("SHA256SUMS")==sums(p),"exact PR candidate manifest")
        out.mkdir(mode=0o700)
        for name in ("BUILD-INFO.txt","SHA256SUMS",ARCHIVE):
            with z.open(name) as src,(out/name).open("xb") as dst:
                shutil.copyfileobj(src,dst,1024*1024)
    req((out/ARCHIVE).stat().st_size==inner_bytes and sha(out/ARCHIVE)==p["inner_sha256"],"inner archive bytes")

def main():
    if len(sys.argv)==3 and sys.argv[1]=="--print-ids":
        p=validate_pins(json.loads(Path(sys.argv[2]).read_text()))
        for kind in ("candidate","boot"): print(p["artifacts"][kind]["id"])
        return
    req(len(sys.argv)==6,"usage: seal.py PINS META DOWNLOAD PACKAGE EVIDENCE")
    pin,meta,downloads,out,evidence=map(Path,sys.argv[1:])
    p=validate_pins(json.loads(pin.read_text()))
    consumer_context(os.environ,p)
    print("MOUSE82_SEAL phase=producer",flush=True)
    run_verify(*(json.loads((meta/name).read_text()) for name in ("run.json","job.json","merge.json")),p)
    paths={}
    for k,a in p["artifacts"].items():
        print("MOUSE82_SEAL phase=artifact-"+k,flush=True)
        path=downloads/(str(a["id"])+".zip")
        artifact_verify(k,json.loads((meta/(str(a["id"])+".json")).read_text()),path,p)
        paths[k]=path
    print("MOUSE82_SEAL phase=both-abi-boot",flush=True)
    boot_verify(paths["boot"],p)
    # Preserve exactly the already-validated raw producer boot receipts.
    with zipfile.ZipFile(paths["boot"]) as z:
        for name in ("boot-step.log","pe32.log","pe64.log","tested-SHA256SUMS"):
            (evidence/("producer-boot-"+name)).write_bytes(z.read(name))
    print("MOUSE82_SEAL phase=inner-package",flush=True)
    package_verify(paths["candidate"],out,p)
    record=dict(head=p["head"],base=p["base"],merge=p["merge"],merge_tree=p["merge_tree"],run=p["run_id"],
              candidate=p["artifacts"]["candidate"],boot=p["artifacts"]["boot"],inner=p["inner_sha256"],
              patch_tree=p["patch_tree"],series=p["series_sha256"],boot_abi=[32,64])
    (evidence/"archive-seal.json").write_text(json.dumps(record,indent=2)+"\n")
    print("MOUSE82_EXACT_PRODUCT_ARCHIVE_AND_BOOT_SEALED",p["inner_sha256"],(out/ARCHIVE).stat().st_size)

if __name__=="__main__":main()
