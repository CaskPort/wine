#!/usr/bin/env python3
"""Fail-closed provenance guards; synthetic controls, not authentic artifact bytes."""
from copy import deepcopy
import json, pathlib, tempfile
import seal
def check(fn,ok):
    try: fn(); got=True
    except (ValueError,KeyError): got=False
    assert got==ok
commit={"sha":seal.HEAD,"tree":{"sha":"eecc4c276b61a0f46da51d1b03cb61a77989f6c6"},"parents":[{"sha":"a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b"}]}
check(lambda:seal.commit_verify(commit),True)
for field,value in [("sha","wrong"),("tree",{"sha":"wrong"}),("parents",[])]:
    bad=deepcopy(commit);bad[field]=value;check(lambda:seal.commit_verify(bad),False)
run={"id":seal.RUN,"workflow_id":seal.WID,"head_sha":seal.HEAD,"head_branch":seal.BRANCH,"event":"push","run_attempt":1,"path":seal.WP,"repository":{"id":seal.RID},"head_repository":{"id":seal.RID},"status":"completed","conclusion":"failure"}
jobs={"total_count":3,"jobs":[]}
for ident,name,result,labels in [
    (159587679603,"build","success",{"Require exact parent, source scope and fixture hashes":"success","Strict apply and exact source-contract regression":"success","Build":"success","Package WOW64 candidate (M1a, not a release)":"success","Upload sole unverified candidate":"success","Upload build evidence":"success"}),
    (159614014060,"wayland (32)","failure",{"Verify exact same-run artifact and manifest":"success","Real native Wayland startup and known fault/wait controls":"success","Twenty-three independent seat mouse and OLE cases after startup":"failure"}),
    (159614014132,"wayland (64)","failure",{"Verify exact same-run artifact and manifest":"success","Real native Wayland startup and known fault/wait controls":"success","Twenty-three independent seat mouse and OLE cases after startup":"failure"})]:
    jobs["jobs"].append(dict(id=ident,name=name,conclusion=result,head_sha=seal.HEAD,run_id=seal.RUN,run_attempt=1,status="completed",steps=[dict(name=k,status="completed",conclusion=v) for k,v in labels.items()]))
check(lambda:seal.run_verify(run,jobs),True)
for field,value in [("id",202),("run_attempt",2),("head_sha","wrong"),("conclusion","success"),("event","pull_request")]:
    bad=deepcopy(run);bad[field]=value;check(lambda:seal.run_verify(bad,jobs),False)
for i in (0,1,2):
    bad=deepcopy(jobs);bad["jobs"][i]["steps"][0]["conclusion"]="cancelled";check(lambda:seal.run_verify(run,bad),False)
with tempfile.TemporaryDirectory() as td:
    p=pathlib.Path(td)/"blob";p.write_bytes(b"sealed test payload")
    k="candidate"
    seal.SIZES[k]=p.stat().st_size;seal.DIGESTS[k]=seal.sha(p)
    meta=dict(id=seal.AIDS[k],name=seal.NAMES[k],digest="sha256:"+seal.DIGESTS[k],expired=False,expires_at=seal.EXPIRES[k],
              size_in_bytes=seal.SIZES[k],workflow_run=dict(id=seal.RUN,head_sha=seal.HEAD,head_branch=seal.BRANCH,repository_id=seal.RID,head_repository_id=seal.RID))
    check(lambda:seal.artifact_verify(k,meta,p),True)
    for field,value in [("expired",True),("name","wrong"),("size_in_bytes",1),("digest","sha256:wrong")]:
        bad=deepcopy(meta);bad[field]=value;check(lambda:seal.artifact_verify(k,bad,p),False)
    p.write_bytes(b"sealed test payloae");check(lambda:seal.artifact_verify(k,meta,p),False)
print("SDL_PUSH_SEAL_CONTROLS_PASS 3 positive + 16 negative")
