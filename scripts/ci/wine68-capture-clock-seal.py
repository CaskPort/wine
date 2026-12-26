#!/usr/bin/env python3
"""Exact normal PR build+boot replay. Null producer pins intentionally refuse to run."""
import datetime as dt
import hashlib,json,os,re,shutil,stat,subprocess as sp,sys,zipfile
from pathlib import Path
REPO='CaskPort/wine';RID=1389904798;BASE='a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b'
PATCH='ee0c548ae9f84674336dc4ef4a5330b8e064eb16';SERIES='07f8be1a222d6a0b231cf70e5e4e80c511e683921e021d82040a54b11b019b7f'
CONSUMER='dot/diag-wine68-capture-clock'; ARCHIVE='wine-wow64.tar.zst'
BOOT={'boot-step.log','pe32.log','pe64.log','tested-SHA256SUMS'}
STEPS=('Checkout','Run PR tool fixture tests','Install build dependencies','Apply all patchsets',
       'Regenerate protocol headers (same as GE prep, autoreconf omitted: breaks top-level Makefile generation)',
       'Restore compiler cache','Configure (WOW64)','Build','Package WOW64 candidate (M1a, not a release)',
       'Upload unverified WOW64 candidate','Download the exact candidate from this workflow',
       'Smoke PE32 and PE64 in fresh prefixes (M1b, boot only)','Upload WOW64 boot evidence','Compiler cache stats','Save compiler cache')
# GitHub UI normalizes the source step label from the historical workflow; require exact actual name
# from pinned producer metadata, not a semantically different step.
STEPS=tuple(x.replace('same as GE prep, autoreconf omitted','same as GE prep; autoreconf omitted') for x in STEPS)

def req(ok,msg):
    if not ok: raise ValueError('CAPTURE_CLOCK_SEAL: '+msg)
def hexd(s,n):return isinstance(s,str) and re.fullmatch(r'[0-9a-f]{'+str(n)+r'}',s) is not None
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def info(c):
    ref=f"refs/pull/{c['pr']}/merge"
    return (f"source_sha={c['merge']}\nsource_ref={ref}\nrepository={REPO}\nworkflow={REPO}/.github/workflows/build.yml@{ref}\n"
            f"run_id={c['run']}\nrun_attempt=1\npatch_tree_sha={c['patchtree']}\nseries_sha256={c['series']}\nruntime_gate=not_run\n").encode()
def sums(c):return f"{c['inner_sha256']}  {ARCHIVE}\n".encode()
def config(path):
    c=json.loads(path.read_text())
    req(set(c)=={'schema','role','patchtree','series','base','head','tree','merge','branch','pr','run','job','workflow_id','candidate','boot','inner_bytes','inner_sha256'} and c['schema']==1 and c['role'] in ('baseline','candidate'),'schema/base')
    if c['role']=='baseline':
        req((c['base'],c['head'],c['tree'],c['merge'],c['branch'],c['pr'],c['run'],c['job'],c['workflow_id'],c['patchtree'],c['series'])==('6412bf8f4074ee229683e0c9d69ae3b42361cbda',BASE,'fb87cbc7f0ff8e50307f08c0f3b945d407866797','1740d11f327c11dff2903c248b013329de36362e','dot/wine59-mpeg1-parser-eos',68,51620870350,159556089649,400219039,'21edd64509f8e9e673a0c531032483a724ab5b00','4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3'),'exact original baseline')
    else: req(c['base']==BASE and c['patchtree']==PATCH and c['series']==SERIES,'candidate base/patchtree')
    req(all(hexd(c[x],40) for x in ('head','tree','merge')) and len({c['base'],c['head'],c['merge']})==3,'exact commit pins')
    req(isinstance(c['branch'],str) and re.fullmatch(r'dot/[A-Za-z0-9_./-]{1,120}',c['branch']) and c['branch']!=CONSUMER,'product branch')
    req(all(type(c[x]) is int and c[x]>0 for x in ('pr','run','job','workflow_id','inner_bytes')) and c['inner_bytes']<=650_000_000 and hexd(c['inner_sha256'],64),'producer ids/inner')
    for k in ('candidate','boot'):
        a=c[k];req(isinstance(a,dict) and set(a)=={'id','bytes','sha256','expires'} and type(a['id']) is int and a['id']>0
            and type(a['bytes']) is int and 0<a['bytes']<=(650_100_000 if k=='candidate' else 262144)
            and hexd(a['sha256'],64) and isinstance(a['expires'],str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z',a['expires']),'artifact pin '+k)
    req(c['candidate']['id']!=c['boot']['id'],'distinct artifacts')
    return c

def context():
    e=os.environ
    req(e.get('GITHUB_REPOSITORY')==REPO and e.get('GITHUB_REPOSITORY_ID')==str(RID) and e.get('GITHUB_REF')=='refs/heads/'+CONSUMER
        and e.get('RUNNER_ENVIRONMENT')=='github-hosted' and e.get('GITHUB_EVENT_NAME')=='push' and e.get('GITHUB_RUN_ATTEMPT')=='1','consumer scope')
def one(job,name):
    steps=[s for s in job['steps'] if s['name']==name]
    req(len(steps)==1 and steps[0]['status']=='completed' and steps[0]['conclusion']=='success','producer step '+name)
def metadata(run,head,merge,job,c):
    req(run['id']==c['run'] and run['head_sha']==c['head'] and run['head_branch']==c['branch'] and run['workflow_id']==c['workflow_id']
        and run['repository']['id']==run['head_repository']['id']==RID and run['run_attempt']==1 and run['event']=='pull_request' and run['path']=='.github/workflows/build.yml' and run['status']=='completed' and run['conclusion']=='success','normal producer run')
    req(sum(p['number']==c['pr'] and p['head']['sha']==c['head'] and p['base']['sha']==c['base'] for p in run['pull_requests'])==1,'producer pull request')
    req(head['sha']==c['head'] and head['tree']['sha']==c['tree'],'product head')
    if c['role']=='candidate':req([p['sha'] for p in head['parents']]==[c['base']],'direct candidate parent')
    req(merge['sha']==c['merge'] and merge['tree']['sha']==c['tree'] and [p['sha'] for p in merge['parents']]==[c['base'],c['head']],'synthetic merge tree and parents')
    req(job['id']==c['job'] and job['run_id']==c['run'] and job['run_attempt']==1 and job['head_sha']==c['head'] and job['name']=='WOW64 build (i386,x86_64)' and job['status']=='completed' and job['conclusion']=='success','normal producer job')
    for step in STEPS:one(job,step)
    req(not any(s['conclusion']=='failure' for s in job['steps']),'failed producer step')
def artifact(a,c,k,now=None):
    now=now or dt.datetime.now(dt.timezone.utc);p=c[k];w=a['workflow_run'];name=f"wow64-{'candidate' if k=='candidate' else 'boot-log'}-{c['merge']}-1"
    req(a['id']==p['id'] and a['name']==name and a['digest']=='sha256:'+p['sha256'] and a['size_in_bytes']==p['bytes'] and a['expired'] is False and a['expires_at']==p['expires']
        and dt.datetime.fromisoformat(p['expires'].replace('Z','+00:00'))>now+dt.timedelta(minutes=15)
        and w['id']==c['run'] and w['head_sha']==c['head'] and w['head_branch']==c['branch'] and w['repository_id']==w['head_repository_id']==RID,'artifact '+k)
def members(z,names,limits):
    infos=z.infolist();req(len(infos)==len(names) and {i.filename for i in infos}==set(names),'exact ZIP members')
    for i in infos:req(not i.is_dir() and ((i.external_attr>>16)&0o170000) in (0,stat.S_IFREG) and not i.flag_bits&1 and 0<i.file_size<=limits[i.filename],'regular bounded member '+i.filename)
    return infos
def checksum(p,pin):req(p.stat().st_size==pin['bytes'] and sha(p)==pin['sha256'],'outer ZIP digest')
def verify_package(p,c):
    req({x.name for x in p.iterdir()}=={'BUILD-INFO.txt','SHA256SUMS',ARCHIVE} and all(x.is_file() and not x.is_symlink() for x in p.iterdir()),'exact package inventory')
    req((p/'BUILD-INFO.txt').read_bytes()==info(c) and (p/'SHA256SUMS').read_bytes()==sums(c),'manifest match')
    req((p/ARCHIVE).stat().st_size==c['inner_bytes'] and sha(p/ARCHIVE)==c['inner_sha256'],'inner seal')
def extract(path,p,c):
    checksum(path,c['candidate']);p.mkdir(mode=0o700)
    with zipfile.ZipFile(path) as z:
        limits={'BUILD-INFO.txt':len(info(c)),'SHA256SUMS':len(sums(c)),ARCHIVE:c['inner_bytes']}
        for x in members(z,limits,limits):
            req(x.file_size==limits[x.filename],'exact candidate member size')
            with z.open(x) as src,(p/x.filename).open('xb') as dst:shutil.copyfileobj(src,dst,1024*1024)
    verify_package(p,c)
def boot(path,c):
    checksum(path,c['boot'])
    with zipfile.ZipFile(path) as z:
        names=BOOT|({'mpeg1-pass.log','mpeg1-source.log'} if c['role']=='baseline' else set())
        members(z,names,{n:65536 for n in names});req(z.read('tested-SHA256SUMS')==sums(c),'original boot inner')
        if c['role']=='baseline':
            req(z.read('mpeg1-pass.log')==b'MPEG1_VERIFIED PE64 PE32\n' and z.read('mpeg1-source.log')==f"MPEG1_BASE={c['base']} HEAD={c['head']} MERGE={c['merge']}\n".encode(),'historical MPEG1 boot receipt')
        log=z.read('boot-step.log').splitlines()
        for bits in (32,64):req(z.read(f'pe{bits}.log').splitlines().count(f'wow64-probe-ok:{bits}'.encode())==1 and log.count(f'PASS PE{bits} (fresh prefix)'.encode())==1,'original PE boot '+str(bits))
def api(e,p,t):
    with p.open('xb') as f:sp.run(['gh','api','--hostname','github.com',f'repos/{REPO}/{e}'],stdout=f,timeout=t,check=True)
def load(w,n):return json.loads((w/f'{n}.json').read_text())
def check(w,c):
    metadata(*(load(w,n) for n in ('run','head','merge','job')),c)
    for k in ('candidate','boot'):artifact(load(w,k),c,k)
def fetch(cfg,w,p):
    context();c=config(cfg);w.mkdir(mode=0o700)
    for n,e in (('run',f"actions/runs/{c['run']}"),('head',f"git/commits/{c['head']}"),('merge',f"git/commits/{c['merge']}"),('job',f"actions/jobs/{c['job']}"),('candidate',f"actions/artifacts/{c['candidate']['id']}"),('boot',f"actions/artifacts/{c['boot']['id']}")):
        api(e,w/f'{n}.json',30)
    check(w,c)
    api(f"actions/artifacts/{c['candidate']['id']}/zip",w/'candidate.zip',240);extract(w/'candidate.zip',p,c);(w/'candidate.zip').unlink()
    api(f"actions/artifacts/{c['boot']['id']}/zip",w/'boot.zip',60);boot(w/'boot.zip',c)
def verify(cfg,w,p,b,out):
    context();c=config(cfg);check(w,c);boot(w/'boot.zip',c);verify_package(p,c)
    req((b/'tested-SHA256SUMS').read_bytes()==sums(c),'fresh boot exact inner');log=(b/'boot-step.log').read_bytes().splitlines()
    for bits in (32,64):req((b/f'pe{bits}.log').read_bytes().splitlines().count(f'wow64-probe-ok:{bits}'.encode())==1 and log.count(f'PASS PE{bits} (fresh prefix)'.encode())==1,'fresh boot '+str(bits))
    for n in ('run','head','merge','job','candidate','boot'):shutil.copyfile(w/f'{n}.json',out/f'producer-{n}.json')
    for n in ('BUILD-INFO.txt','SHA256SUMS'):shutil.copyfile(p/n,out/n)
    (out/'archive-seal.json').write_text(json.dumps(dict(product_head=c['head'],product_tree=c['tree'],merge=c['merge'],producer=c['run'],artifact=c['candidate'],inner=c['inner_sha256'],patch_tree=c['patchtree'],role=c['role'],consumer=os.environ['GITHUB_SHA'],fresh_boot='PE32 PE64'),sort_keys=True)+'\n')
if __name__=='__main__':
    action=sys.argv[1];a=list(map(Path,sys.argv[2:]));
    if action=='fetch':fetch(*a)
    elif action=='verify':verify(*a)
    else:raise ValueError('unknown action')
