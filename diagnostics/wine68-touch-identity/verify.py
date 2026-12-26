"""Verify same-run diagnostic artifact against immutable build job outputs."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import zipfile

ARCHIVE="wine-wow64.tar.zst"
REPO="CaskPort/wine"
REF="refs/heads/dot/diag-wine68-touch-identity"
WORKFLOW=f"{REPO}/.github/workflows/wine68-touch-identity.yml@{REF}"

def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

def require(ok,label):
    if not ok:raise ValueError("TOUCH_IDENTITY_SEAL: "+label)

def verify(meta, zip_path, package, env):
    PATCH_TREE, SERIES = env["EXPECTED_PATCH_TREE"], env["EXPECTED_SERIES"]
    require(re.fullmatch(r"[0-9a-f]{40}",PATCH_TREE) is not None and re.fullmatch(r"[0-9a-f]{64}",SERIES) is not None, "patch provenance syntax")
    head,run,aid=env["GITHUB_SHA"],int(env["GITHUB_RUN_ID"]),int(env["EXPECTED_ARTIFACT_ID"])
    digest=env["EXPECTED_ARTIFACT_DIGEST"].removeprefix("sha256:")
    inner=env["EXPECTED_INNER"]
    require(re.fullmatch(r"[0-9a-f]{40}",head) is not None and re.fullmatch(r"[0-9a-f]{64}",digest) is not None
            and re.fullmatch(r"[0-9a-f]{64}",inner) is not None,"hash syntax")
    require(env["GITHUB_REPOSITORY"]==REPO and env["GITHUB_REPOSITORY_ID"]=="1389904798"
            and env["GITHUB_REF"]==REF and env["GITHUB_RUN_ATTEMPT"]=="1"
            and env["RUNNER_ENVIRONMENT"]=="github-hosted" and env["GITHUB_EVENT_NAME"]=="push","consumer context")
    work=meta["workflow_run"]
    require(meta["id"]==aid and meta["name"]==f"wine68-touch-identity-candidate-{head}-1"
            and meta["digest"]=="sha256:"+digest and meta["expired"] is False
            and work["id"]==run and work["head_sha"]==head and work["head_branch"]==REF.removeprefix("refs/heads/")
            and work["repository_id"]==1389904798 and work["head_repository_id"]==1389904798,
            "artifact identity and producer run")
    require(zip_path.stat().st_size==meta["size_in_bytes"] and 0<zip_path.stat().st_size<800_000_000
            and sha(zip_path)==digest,"outer archive size/digest")
    info=(f"source_sha={head}\nsource_ref={REF}\nrepository={REPO}\nworkflow={WORKFLOW}\nrun_id={run}\n"
          f"run_attempt=1\npatch_tree_sha={PATCH_TREE}\nseries_sha256={SERIES}\nruntime_gate=not_run\n").encode()
    sums=f"{inner}  {ARCHIVE}\n".encode()
    with zipfile.ZipFile(zip_path) as z:
        entries=z.infolist()
        require(len(entries)==3 and {x.filename for x in entries}=={"BUILD-INFO.txt","SHA256SUMS",ARCHIVE},
                "exact ZIP files")
        for x in entries:
            require(not x.is_dir() and ((x.external_attr>>16)&0o170000) in (0,stat.S_IFREG)
                    and not x.flag_bits&1,"regular unencrypted archive member")
            limit=len(info) if x.filename=="BUILD-INFO.txt" else len(sums) if x.filename=="SHA256SUMS" else 750_000_000
            require(0<x.file_size<=limit,"archive member bound")
        require(z.read("BUILD-INFO.txt")==info and z.read("SHA256SUMS")==sums,"exact package manifest")
        package.mkdir(mode=0o700)
        for x in entries:
            with z.open(x) as src,(package/x.filename).open("xb") as dst:
                shutil.copyfileobj(src,dst,1024*1024)
    require(sha(package/ARCHIVE)==inner,"inner archive digest")
    return dict(head=head,run=run,id=aid,outer=digest,inner=inner,patch_tree=PATCH_TREE,series=SERIES)

if __name__=="__main__":
    meta,z,pkg,out=map(Path,sys.argv[1:])
    result=verify(json.loads(meta.read_text()),z,pkg,os.environ)
    out.write_text(json.dumps(result,indent=2)+"\n")
    print("TOUCH_IDENTITY_SAME_RUN_ARCHIVE_SEALED",result["inner"])
