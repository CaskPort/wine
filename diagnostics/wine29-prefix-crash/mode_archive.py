"""Sealed old #68 / clean #83 archive admission; null candidate fails closed."""
import hashlib,json,os,posixpath,re,shutil,stat,subprocess as sp,sys,tarfile,zipfile
from pathlib import Path
FIELDS={'artifact','run','head','branch','merge','pr','patch_tree','series_sha','outer_size','outer_sha','inner_size','inner_sha','applied_sysparams_sha','boot'}
BASE='a057fd177e1a8380c576ab9265681372ab8ef36ddba619bcf774240ddbfa2389'
FIX='52aab722eb4bf8bf730f7a0d4e9b657f1a5b4d7571675ca2c100305ba51e1ec9'
CANDIDATE_HEAD='9cccbe9e9f6776ed87741e1c4a698193a600f819'
REPO_ID=1389904798
def req(ok,msg):
    if not ok:raise ValueError(msg)
def hexn(x,n):return isinstance(x,str) and re.fullmatch(f'[0-9a-f]{{{n}}}',x) is not None
def positive(x,cap):return type(x) is int and 0<x<=cap
def validate(pin,role):
    req(isinstance(pin,dict) and set(pin)==FIELDS,'unfilled/invalid '+role+' pin')
    req(all(positive(pin[k],2**63-1) for k in ('artifact','run','pr')),'id field')
    req(all(hexn(pin[k],40) for k in ('head','merge','patch_tree')) and all(hexn(pin[k],64) for k in ('outer_sha','inner_sha','series_sha','applied_sysparams_sha')),'seal format')
    req(positive(pin['outer_size'],600*1024**2),'outer size field')
    inner_size=pin['inner_size']
    # Only the exact #83 package lacks a separately authenticated inner count.
    # Its exact outer SHA commits the ZIP directory and all bytes, and the
    # independently verified same-package boot pins the uncompressed member SHA.
    req((role=='candidate' and inner_size is None) or
        (positive(inner_size,600*1024**2) and pin['outer_size']>inner_size),'inner size field')
    req(isinstance(pin['branch'],str) and re.fullmatch(r'dot/[a-z0-9-]+',pin['branch']),'branch pin')
    b=pin['boot'];req(isinstance(b,dict) and set(b)=={'artifact','size','sha'} and positive(b['artifact'],2**63-1) and b['artifact']!=pin['artifact'] and positive(b['size'],8*1024**2) and hexn(b['sha'],64),'boot pin')
    if role=='baseline':
        req((pin['pr'],pin['head'],pin['merge'],pin['run'],pin['artifact'],pin['applied_sysparams_sha'])==
            (68,'fa2fa9d5d0ebe5c736ab2aa2bce5697ecfe7281c','4656c10125e51322945ac11eee74bf42f91806e8',51321214284,17658396706,BASE),'not exact historical baseline')
    else:
        req(role=='candidate' and (pin['pr'],pin['head'],pin['merge'],pin['run'],pin['artifact'],pin['applied_sysparams_sha'])==
            (83,CANDIDATE_HEAD,'4ad838b343d808a7f2ed989ef10f30d5b19d3bfa',51985526785,17929987607,FIX),'not exact #83 candidate')
        req((pin['patch_tree'],pin['series_sha'],pin['outer_size'],pin['outer_sha'],pin['inner_sha'],b['artifact'],b['size'],b['sha'])==
            ('95ef93c6e9bc5686ed0391f85295a6f382318735','e715a86b848315f95d083228df4ab73a5290f1bab3c34e29b3c343d64d6480cb',
            521116732,'b8ab30c5213cc03bb9ce4018dcb1600535012ffa6c138c2b254b58f28c8131e7',
            'd15cb42ca6f1e007dc2b5d9c39ddcb9481386270344488e3e5082a64e27e8dac',
            17930735437,865,'a435be058c6764ff00f2183be019c63596795deb0861eefdab7d96387f17fd2c'),'not exact #83 archive/boot seal')
    return pin
def read_pins(path):
    d=json.loads(path.read_text());req(set(d)=={'baseline','candidate'},'pin schema')
    a,b=validate(d['baseline'],'baseline'),validate(d['candidate'],'candidate')
    req(a['run']!=b['run'] and a['artifact']!=b['artifact'] and a['inner_sha']!=b['inner_sha'],'baseline/candidate not independent')
    return d
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def sealed(path,size,hashval):req(path.is_file() and not path.is_symlink() and path.stat().st_size==size and sha(path)==hashval,'archive seal')
def meta_ok(meta,pin,boot=False):
    p=pin['boot'] if boot else {'artifact':pin['artifact'],'size':pin['outer_size'],'sha':pin['outer_sha']}
    name=('wow64-boot-log-' if boot else 'wow64-candidate-')+pin['merge']+'-1'
    r=meta['workflow_run']
    req(meta['id']==p['artifact'] and meta['name']==name and meta['size_in_bytes']==p['size'] and
        meta['digest']=='sha256:'+p['sha'] and meta['expired'] is False and
        (r['id'],r['repository_id'],r['head_repository_id'],r['head_sha'],r['head_branch'])==
        (pin['run'],REPO_ID,REPO_ID,pin['head'],pin['branch']),'GitHub immutable metadata')
def gh(endpoint,output,timeout=30):
    with output.open('xb') as f:sp.run(['gh','api','repos/CaskPort/wine/'+endpoint],stdout=f,check=True,timeout=timeout)
def download(pins,work,evidence):
    for role,p in pins.items():
        run=evidence/(role+'-run.json');gh(f"actions/runs/{p['run']}",run)
        m=json.loads(run.read_text())
        req(m['id']==p['run'] and m['head_sha']==p['head'] and m['head_branch']==p['branch'] and m['event']=='pull_request' and m['run_attempt']==1 and m['status']=='completed' and m['conclusion']=='success' and m['repository']['id']==REPO_ID and m['head_repository']['id']==REPO_ID,'normal successful producer not independently verified')
        for kind,aid in [('package',p['artifact']),('boot',p['boot']['artifact'])]:
            m=evidence/(role+'-'+kind+'.json');gh(f'actions/artifacts/{aid}',m)
            meta_ok(json.loads(m.read_text()),p,kind=='boot')
            dest=work/(role+'-'+kind+'.zip');gh(f'actions/artifacts/{aid}/zip',dest,300)
            if kind=='boot':(evidence/(role+'-boot-proof.json')).write_text(json.dumps(boot_receipt(dest,p),sort_keys=True)+'\n')
            else:sealed(dest,p['outer_size'],p['outer_sha'])
def zip_members(z,limit):
    names=set();total=0
    for x in z.infolist():
        req(x.filename not in names and not x.is_dir() and not x.flag_bits&1 and ((x.external_attr>>16)&0o170000) in (0,stat.S_IFREG),'unsafe ZIP member')
        req(re.fullmatch('[A-Za-z0-9_.-]+',x.filename) and x.filename not in ('.','..'),'unsafe ZIP name')
        total+=x.file_size;req(total<=limit,'ZIP expanded bound');names.add(x.filename)
    return names
def boot_receipt(path,pin):
    b=pin['boot'];sealed(path,b['size'],b['sha'])
    with zipfile.ZipFile(path) as z:
        n=zip_members(z,32*1024**2)
        req({'tested-SHA256SUMS','pe32.log','pe64.log','boot-step.log'}<=n,'boot receipt members')
        req(z.read('tested-SHA256SUMS')==f"{pin['inner_sha']}  wine-wow64.tar.zst\n".encode(),'boot package hash')
        raw=z.read('boot-step.log').replace(b'\r\n',b'\n')
        for bits in (32,64):
            req(z.read(f'pe{bits}.log').replace(b'\r\n',b'\n').splitlines().count(f'wow64-probe-ok:{bits}'.encode())==1,'boot ABI marker')
            req(raw.splitlines().count(f'PASS PE{bits} (fresh prefix)'.encode())==1,'boot runtime success')
        return dict(sha256=b['sha'],inner_sha=pin['inner_sha'],abi=[32,64],normal_run=pin['run'])
def canonical(name):
    if name in ('.','./'):return '.'
    if name.startswith('./'):name=name[2:]
    req(name and not name.startswith('/') and '\\' not in name and all(x not in ('','.','..') for x in name.split('/')) and all(ord(c)>=32 for c in name),'bad tar path')
    return name
def check_tar(tar):
    entries={};folded=set();total=0
    with tarfile.open(tar) as t:
        for m in t:
            n=canonical(m.name);req(n not in entries and n.casefold() not in folded and not m.mode&0o6000,'duplicate/colliding/special tar mode');folded.add(n.casefold())
            if m.isdir():r=('dir',None)
            elif m.isreg():
                total+=m.size;req(0<=m.size<100*1024**2 and total<4*1024**3,'tar size bound');r=('file',None)
            elif m.issym() or m.islnk():
                link=m.linkname
                req(link and not link.startswith('/') and '\\' not in link and all(ord(c)>=32 for c in link),'unsafe link')
                target=posixpath.normpath(posixpath.join(posixpath.dirname(n),link)) if m.issym() else canonical(link)
                req(target not in ('..','') and not target.startswith('../') and not target.startswith('/'),'escaping link')
                r=('symlink' if m.issym() else 'hardlink',target)
            else:raise ValueError('unsupported tar member')
            req(n!='.' or r[0]=='dir','bad tar root');entries[n]=r
    req(entries.get('.')==('dir',None),'missing tar root')
    for n,(kind,target) in entries.items():
        if n!='.':req(entries.get(posixpath.dirname(n) or '.')==('dir',None),'non-directory tar parent')
        if target is not None:
            seen={n}
            while target in entries and entries[target][1] is not None:
                req(target not in seen,'link cycle');seen.add(target);target=entries[target][1]
            req(target in entries and (kind!='hardlink' or entries[target][0]=='file'),'dangling/nonregular hardlink')
def inner_member_size(z,pin):
    # Call only after exact outer seal, unique safe ZIP members and manifest.
    n=z.getinfo('wine-wow64.tar.zst').file_size
    req(positive(n,600*1024**2) and n<pin['outer_size'],'archive member exceeds size bound')
    req(pin['inner_size'] is None or n==pin['inner_size'],'archive size')
    return n
def extract(path,pin,target,work):
    sealed(path,pin['outer_size'],pin['outer_sha'])
    inner=work/'package.tar.zst';tar=work/'package.tar'
    with zipfile.ZipFile(path) as z:
        req(zip_members(z,601*1024**2)=={'BUILD-INFO.txt','SHA256SUMS','wine-wow64.tar.zst'},'candidate ZIP members')
        ref=f"refs/pull/{pin['pr']}/merge"
        manifest=(f"source_sha={pin['merge']}\nsource_ref={ref}\nrepository=CaskPort/wine\nworkflow=CaskPort/wine/.github/workflows/build.yml@{ref}\n"
                  f"run_id={pin['run']}\nrun_attempt=1\npatch_tree_sha={pin['patch_tree']}\nseries_sha256={pin['series_sha']}\nruntime_gate=not_run\n").encode()
        req(z.read('BUILD-INFO.txt')==manifest and z.read('SHA256SUMS')==f"{pin['inner_sha']}  wine-wow64.tar.zst\n".encode(),'exact build manifest')
        n=inner_member_size(z,pin)
        with z.open('wine-wow64.tar.zst') as src,inner.open('xb') as dest:
            copied=0
            while True:
                chunk=src.read(1024**2)
                if not chunk:break
                copied+=len(chunk);req(copied<=n,'archive member copy exceeds declared size')
                dest.write(chunk)
            req(copied==n,'archive member short copy')
    sealed(inner,n,pin['inner_sha'])
    sp.run(['zstd','-dq','-o',str(tar),str(inner)],check=True,timeout=120)
    req(tar.stat().st_size<4*1024**3,'expanded tar cap');check_tar(tar)
    target.mkdir()
    with tarfile.open(tar) as t:t.extractall(target,filter='data')
    tar.unlink();inner.unlink()
    req((target/'bin/wine').is_file() and (target/'bin/wineserver').is_file(),'staged loader/server missing')
    return dict(inner_size=n,inner_size_pre_pinned=pin['inner_size'] is not None,inner_sha=pin['inner_sha'])
if __name__=='__main__':
    args=list(map(Path,sys.argv[1:]));req(len(args)==3,'pins work evidence');download(read_pins(args[0]),*args[1:])
