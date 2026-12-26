from pathlib import Path
import hashlib
import tempfile
import zipfile
from stage1_verify import verify,REPO,REF,WORKFLOW,SERIES,ARCHIVE

head='a'*40
PATCH_TREE='c'*40
raw=b"synthetic fixture only"
inner=hashlib.sha256(raw).hexdigest()
env=dict(GITHUB_SHA=head,GITHUB_RUN_ID="77",EXPECTED_ARTIFACT_ID="88",GITHUB_REPOSITORY=REPO,
         GITHUB_REPOSITORY_ID="1389904798",GITHUB_REF=REF,GITHUB_RUN_ATTEMPT="1",
         RUNNER_ENVIRONMENT="github-hosted",GITHUB_EVENT_NAME="push",EXPECTED_INNER=inner,EXPECTED_PATCH_TREE=PATCH_TREE)
info=(f"source_sha={head}\nsource_ref={REF}\nrepository={REPO}\nworkflow={WORKFLOW}\nrun_id=77\n"
      f"run_attempt=1\npatch_tree_sha={PATCH_TREE}\nseries_sha256={SERIES}\nruntime_gate=not_run\n")
sums=f"{inner}  {ARCHIVE}\n"
def trial(change=None,metadata=None,envchange=None):
    with tempfile.TemporaryDirectory() as p:
        p=Path(p);z=p/"artifact.zip"
        files={"BUILD-INFO.txt":info,"SHA256SUMS":sums,ARCHIVE:raw}
        if change:change(files)
        with zipfile.ZipFile(z,"w") as f:
            for n,c in files.items():f.writestr(n,c)
        d=hashlib.sha256(z.read_bytes()).hexdigest()
        e=env|{"EXPECTED_ARTIFACT_DIGEST":d}
        a=dict(id=88,name=f"wine68-x11-relative-stage1-candidate-{head}-1",digest="sha256:"+d,
               expired=False,size_in_bytes=z.stat().st_size,workflow_run=dict(id=77,head_sha=head,
                 head_branch=REF.removeprefix("refs/heads/"),repository_id=1389904798,head_repository_id=1389904798))
        if metadata:metadata(a)
        if envchange:e.update(envchange)
        expected=not any((change,metadata,envchange))
        try:verify(a,z,p/"pkg",e)
        except ValueError:assert not expected
        else:assert expected
trial()
for ch in (lambda x:x.update({"extra":b"foo"}),lambda x:x.update({"BUILD-INFO.txt":info.replace(head,"b"*40)}),
           lambda x:x.update({ARCHIVE:b"wrong"}),lambda x:x.update({"SHA256SUMS":sums.replace(inner,"b"*64)})):
    trial(change=ch)
for m in (lambda a:a.update(id=99),lambda a:a["workflow_run"].update(id=99),
          lambda a:a["workflow_run"].update(head_sha="b"*40),lambda a:a.update(expired=True),
          lambda a:a.update(size_in_bytes=1)):
    trial(metadata=m)
for e in ({"EXPECTED_ARTIFACT_DIGEST":"b"*64},{"GITHUB_RUN_ATTEMPT":"2"},{"GITHUB_REF":"refs/heads/other"},{"EXPECTED_PATCH_TREE":"d"*40}):
    trial(envchange=e)
print("13 negative + 1 positive archive-seal controls pass")
