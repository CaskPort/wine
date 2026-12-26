#!/usr/bin/env python3
"""Synthetic fail-closed verifier controls, not producer artifact claims."""
from copy import deepcopy
import datetime as dt
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile
import seal

counts={True:0,False:0}
def control(fn,expected):
    try:fn();got=True
    except (ValueError,KeyError,AttributeError,TypeError,zipfile.BadZipFile):got=False
    assert got==expected,(got,expected)
    counts[expected]+=1

def zip_write(path,entries):
    with zipfile.ZipFile(path,"w") as z:
        for k,v in entries.items():z.writestr(k,v)

template=dict(seal.FIXED,inner_sha256=None,artifacts={kind:dict(id=None,name=None,bytes=None,sha256=None,expires_at=None) for kind in ("candidate","boot")})
control(lambda:seal.validate_pins(template),False)

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    candidate=root/"candidate.zip";boot=root/"boot.zip"
    inner=b"synthetic payload only"
    p=deepcopy(template)
    p["inner_sha256"]=hashlib.sha256(inner).hexdigest()
    # Deliberately fictitious *unit-test* IDs. Production pins stay null until
    # the actual producer candidate and boot receipt are observed.
    expiry=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=1)).isoformat()
    for kind,aid,prefix in (("candidate",101,"wow64-candidate-"),("boot",102,"wow64-boot-log-")):
        p["artifacts"][kind].update(id=aid,name=prefix+p["merge"]+"-1",expires_at=expiry)
    entries={"BUILD-INFO.txt":seal.info(p),"SHA256SUMS":seal.sums(p),seal.ARCHIVE:inner}
    boot_entries={"boot-step.log":b"PASS PE32 (fresh prefix)\nPASS PE64 (fresh prefix)\n",
                 "pe32.log":b"wow64-probe-ok:32\r\n","pe64.log":b"wow64-probe-ok:64\r\n",
                 "tested-SHA256SUMS":seal.sums(p)}
    zip_write(candidate,entries);zip_write(boot,boot_entries)
    for kind,path in (("candidate",candidate),("boot",boot)):
        p["artifacts"][kind].update(bytes=path.stat().st_size,sha256=seal.sha(path))
    control(lambda:seal.validate_pins(p),True)
    for key,value in [("head","wrong"),("merge","wrong"),("merge_tree","wrong"),("inner_sha256",None)]:
        bad=deepcopy(p);bad[key]=value;control(lambda:seal.validate_pins(bad),False)
    bad=deepcopy(p);bad["inner_bytes"]=0;control(lambda:seal.validate_pins(bad),False)
    bad=deepcopy(p);bad["artifacts"]["candidate"]["id"]=bad["artifacts"]["boot"]["id"]
    control(lambda:seal.validate_pins(bad),False)
    bad=deepcopy(p);bad["artifacts"]["boot"]["expires_at"]="2020-01-01T00:00:00Z"
    control(lambda:seal.validate_pins(bad),False)

    run=dict(id=p["run_id"],workflow_id=p["workflow_id"],head_sha=p["head"],head_branch=p["head_branch"],event="pull_request",
             run_attempt=1,path=".github/workflows/build.yml",repository={"id":p["repository_id"]},
             head_repository={"id":p["repository_id"]},status="completed",conclusion="success",
             pull_requests=[dict(number=82,head={"sha":p["head"]},base={"sha":p["base"]})])
    job=dict(id=p["job_id"],name="WOW64 build (i386,x86_64)",run_id=p["run_id"],head_sha=p["head"],run_attempt=1,
             status="completed",conclusion="success",steps=[dict(name=n,status="completed",conclusion="success") for n in seal.MUST_PASS])
    merge=dict(sha=p["merge"],tree={"sha":p["merge_tree"]},parents=[{"sha":p["base"]},{"sha":p["head"]}])
    control(lambda:seal.run_verify(run,job,merge,p),True)
    empty=deepcopy(run);empty["pull_requests"]=[]
    control(lambda:seal.run_verify(empty,job,merge,p),True)
    for key,value in [("id",0),("head_sha","wrong"),("event","push"),("conclusion","failure"),("run_attempt",2),
                      ("pull_requests",[dict(number=83,head={"sha":p["head"]},base={"sha":p["base"]})])]:
        bad=deepcopy(run);bad[key]=value;control(lambda:seal.run_verify(bad,job,merge,p),False)
    for key,value in [("sha","wrong"),("tree",{"sha":"wrong"}),("parents",list(reversed(merge["parents"])))]:
        bad=deepcopy(merge);bad[key]=value;control(lambda:seal.run_verify(run,job,bad,p),False)
    bad=deepcopy(job);bad["steps"][-2]["conclusion"]="failure"
    control(lambda:seal.run_verify(run,bad,merge,p),False)
    bad=deepcopy(job);bad["steps"].pop()
    control(lambda:seal.run_verify(run,bad,merge,p),False)
    for kind,path in (("candidate",candidate),("boot",boot)):
        a=p["artifacts"][kind]
        meta=dict(id=a["id"],name=a["name"],digest="sha256:"+a["sha256"],expired=False,expires_at=a["expires_at"],
                  size_in_bytes=a["bytes"],workflow_run=dict(id=p["run_id"],head_sha=p["head"],head_branch=p["head_branch"],
                  repository_id=p["repository_id"],head_repository_id=p["repository_id"]))
        control(lambda:seal.artifact_verify(kind,meta,path,p),True)
        bad=deepcopy(meta);bad["workflow_run"]["head_sha"]="wrong"
        control(lambda:seal.artifact_verify(kind,bad,path,p),False)
        bad=deepcopy(meta);bad["expired"]=True
        control(lambda:seal.artifact_verify(kind,bad,path,p),False)
        bad=deepcopy(meta);bad["digest"]="sha256:"+"0"*64
        control(lambda:seal.artifact_verify(kind,bad,path,p),False)
        tampered=root/f"tampered-{kind}.zip"
        blob=path.read_bytes();tampered.write_bytes(blob[:-1]+bytes([blob[-1]^1]))
        control(lambda:seal.artifact_verify(kind,meta,tampered,p),False)

    control(lambda:seal.boot_verify(boot,p),True)
    for k,val in (("pe32.log",b"wow64-probe-ok:64\n"),("pe64.log",b"missing\n"),("tested-SHA256SUMS",b"incorrect\n"),
                  ("boot-step.log",b"PASS PE32 (fresh prefix)\n")):
        bad=dict(boot_entries);bad[k]=val;z=root/f"bad-{k}.zip";zip_write(z,bad)
        control(lambda:seal.boot_verify(z,p),False)
    bad=dict(boot_entries);bad["unexpected"]=b"x";z=root/"extra.zip";zip_write(z,bad)
    control(lambda:seal.boot_verify(z,p),False)
    control(lambda:seal.package_verify(candidate,root/"good-package",p),True)
    for i,(key,val) in enumerate((("BUILD-INFO.txt",seal.info(p).replace(b"refs/pull/82/merge",b"refs/pull/81/merge")),
               ("SHA256SUMS",b"bad\n"),(seal.ARCHIVE,b"different payload test"))):
        bad=dict(entries);bad[key]=val;z=root/f"bad-package{i}.zip";zip_write(z,bad)
        control(lambda:seal.package_verify(z,root/f"bad-unpack{i}",p),False)
    bad=dict(entries);bad["../escape"]=b"x";z=root/"traversal.zip";zip_write(z,bad)
    control(lambda:seal.package_verify(z,root/"traversal-pkg",p),False)
print(f"MOUSE82_SEAL_SELFTEST_PASS {counts[True]} positive + {counts[False]} negative")
