"""Verify exact prior Stage2b producer and authenticated red receipt."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import zipfile

spec=importlib.util.spec_from_file_location('stage2b_verify',Path(__file__).with_name('stage2b_verify.py'))
seal=importlib.util.module_from_spec(spec);spec.loader.exec_module(seal)

HEAD='e5a43e3cfb7f4b8308216af032c4976e1c1b5914'
RUN=51994014116
REPO_ID=1389904798
BRANCH='dot/diag-wine68-x11-owner-stage2b'
PATCH_TREE='937f0a62b3c16423e19ebdb48bacdbd5f5e73599'
CANDIDATE=17932755703
OUTER='559bca04d0e3416ce65bc7b7f0dda9b44546071370c1262f278422b6cb7234c1'
INNER='a9bf7fac738b18c56767a0e149be03857ccbc0a889ec4878e1d0b75ce21f8cdf'
RED=17931767673
RED_DIGEST='fddef47ba2af048ccdde988dd1c58ea5da5b9e7827f6b6d62bf148ab8223fafd'
req=seal.require

def check_run(run,jobs):
    req(run['id']==RUN and run['head_sha']==HEAD and run['head_branch']==BRANCH and
        run['event']=='push' and run['run_attempt']==1 and run['status']=='completed' and
        run['conclusion']=='failure' and run['repository']['id']==REPO_ID and
        run['head_repository']['id']==REPO_ID,'exact old workflow run')
    rows=jobs['jobs']
    req(jobs['total_count']==len(rows)==2,'exact old workflow jobs')
    req({(j['id'],j['name'],j['status'],j['conclusion']) for j in rows}==
        {(160758575572,'build','completed','success'),(160778683620,'x11','completed','failure')},
        'old build succeeded and runtime failed')

def check_meta(meta,aid,name,digest,size):
    work=meta['workflow_run']
    req(meta['id']==aid and meta['name']==name and meta['size_in_bytes']==size and
        meta['digest']=='sha256:'+digest and meta['expired'] is False and
        work['id']==RUN and work['head_sha']==HEAD and work['head_branch']==BRANCH and
        work['repository_id']==REPO_ID and work['head_repository_id']==REPO_ID,
        'old artifact provenance')

def verify(run,jobs,cmeta,rmeta,candidate,red,package):
    check_run(run,jobs)
    check_meta(cmeta,CANDIDATE,f'wine68-x11-owner-stage2b-candidate-{HEAD}-1',OUTER,521242096)
    check_meta(rmeta,RED,f'wine68-x11-owner-stage2b-runtime-{HEAD}',RED_DIGEST,16463)
    req(red.stat().st_size==16463 and seal.sha(red)==RED_DIGEST,'old red archive size/digest')
    # The original verifier is a pure producer-manifest check. Supply pinned
    # producer values only to it, never overwrite current runner variables.
    env=dict(GITHUB_SHA=HEAD,GITHUB_RUN_ID=str(RUN),EXPECTED_ARTIFACT_ID=str(CANDIDATE),
        EXPECTED_ARTIFACT_DIGEST=OUTER,EXPECTED_INNER=INNER,EXPECTED_PATCH_TREE=PATCH_TREE,
        GITHUB_REPOSITORY='CaskPort/wine',GITHUB_REPOSITORY_ID=str(REPO_ID),
        GITHUB_REF='refs/heads/'+BRANCH,GITHUB_RUN_ATTEMPT='1',
        RUNNER_ENVIRONMENT='github-hosted',GITHUB_EVENT_NAME='push')
    proof=seal.verify(cmeta,candidate,package,env)
    with zipfile.ZipFile(red) as archive:
        req(json.loads(archive.read('archive-seal.json'))==proof,'old runtime archive matches same candidate')
        check_meta(json.loads(archive.read('artifact.json')),CANDIDATE,
                   f'wine68-x11-owner-stage2b-candidate-{HEAD}-1',OUTER,521242096)
    return dict(producer=proof,old_red=RED,old_red_sha256=RED_DIGEST,
                old_red_runtime='preflight only; no raw delivery; PE64 not run',
                consumer_sha=os.environ['GITHUB_SHA'],consumer_run=int(os.environ['GITHUB_RUN_ID']))

def selftest():
    import copy
    run=dict(id=RUN,head_sha=HEAD,head_branch=BRANCH,event='push',run_attempt=1,
        status='completed',conclusion='failure',repository=dict(id=REPO_ID),
        head_repository=dict(id=REPO_ID))
    jobs=dict(total_count=2,jobs=[
        dict(id=160758575572,name='build',status='completed',conclusion='success'),
        dict(id=160778683620,name='x11',status='completed',conclusion='failure')])
    name=f'wine68-x11-owner-stage2b-candidate-{HEAD}-1'
    meta=dict(id=CANDIDATE,name=name,size_in_bytes=521242096,digest='sha256:'+OUTER,
        expired=False,workflow_run=dict(id=RUN,head_sha=HEAD,head_branch=BRANCH,
        repository_id=REPO_ID,head_repository_id=REPO_ID))
    check_run(run,jobs);check_meta(meta,CANDIDATE,name,OUTER,521242096)
    n=0
    for target,key,value in [('run','head_sha','other'),('run','run_attempt',2),
            ('run','conclusion','success'),('jobs','total_count',3),
            ('build','conclusion','failure'),('runtime','conclusion','success'),
            ('meta','id',RED),('meta','expired',True),('meta','digest','sha256:'+'0'*64),
            ('meta','size_in_bytes',1),('producer','head_sha','other')]:
        r,j,m=map(copy.deepcopy,(run,jobs,meta))
        row={'run':r,'jobs':j,'build':j['jobs'][0],'runtime':j['jobs'][1],
             'meta':m,'producer':m['workflow_run']}[target]
        row[key]=value
        try:
            check_run(r,j);check_meta(m,CANDIDATE,name,OUTER,521242096)
        except ValueError:n+=1
        else:raise AssertionError('admitted invalid '+target+':'+key)
    print(f'STAGE2B_REPLAY_PROVENANCE_SELFTEST_PASS {n} invalid controls')


if __name__=='__main__':
    if sys.argv[1:]==['--selftest']:
        selftest();sys.exit(0)
    run,jobs,cmeta,rmeta,candidate,red,package,out=map(Path,sys.argv[1:])
    req(os.environ['GITHUB_REPOSITORY']=='CaskPort/wine' and os.environ['GITHUB_REPOSITORY_ID']==str(REPO_ID)
        and os.environ['GITHUB_REF']=='refs/heads/'+BRANCH and os.environ['GITHUB_EVENT_NAME']=='push'
        and os.environ['GITHUB_RUN_ATTEMPT']=='1' and os.environ['RUNNER_ENVIRONMENT']=='github-hosted'
        and os.environ['GITHUB_SHA']!=HEAD and int(os.environ['GITHUB_RUN_ID'])!=RUN,'current replay context')
    proof=verify(*(json.loads(p.read_text()) for p in (run,jobs,cmeta,rmeta)),candidate,red,package)
    out.write_text(json.dumps(proof,indent=2)+'\n')
    # Keep original producer seal separate from the replay identity.
    out.with_name('archive-seal.json').write_text(json.dumps(proof['producer'],indent=2)+'\n')
    print('X11_STAGE2B_HISTORICAL_ARCHIVE_SEALED',proof['producer']['inner'])
