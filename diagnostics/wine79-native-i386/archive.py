#!/usr/bin/env python3
"""Seal native-only staged Wine; optional same-run archive-only extraction."""
import hashlib,io,json,os,posixpath,stat,subprocess,sys,tarfile
from pathlib import Path,PurePosixPath
BASE='fbc5e641aaa571fa1cda3c065d5e25d5d4cac617'
PRODUCT_TREE='0a0027bde8ffc1b87386d5a1a405b758bdbb4645'
PRODUCT_MERGE='8620c6ef00c7a859785fd172874498bcb82c8daa'
PATCH='f580faf99b3bdace37973d0579c450634b70d040969dfcfdc9db8c30ab2a0e07'
LOADER='a1a7a16530ef3eb956b0dc1b847dcc82ec6657a2'
DEBUG_PATCH='30c27af07678f9590458385ceadc09648c9f571a888045654374d3bf8a3c7283'
SIGNAL='7d75d5ee53bccd628cb1237310439f2d204b7b5f'
def req(ok,msg):
    if not ok:raise ValueError(msg)
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def git(root,*args):return subprocess.check_output(['git','-C',str(root),*args],text=True).strip()
def meta(root):
    req(git(root,'rev-parse','HEAD^')==BASE and git(root,'rev-parse','HEAD^^{tree}')==PRODUCT_TREE,'product parent/tree')
    return dict(status='PRE_RUNTIME_UNVERIFIED',base=BASE,product_tree=PRODUCT_TREE,product_merge=PRODUCT_MERGE,head=git(root,'rev-parse','HEAD'),
                tree=git(root,'rev-parse','HEAD^{tree}'),patch_tree=git(root,'rev-parse','HEAD:patches'),
                run=os.environ['GITHUB_RUN_ID'],attempt=os.environ['GITHUB_RUN_ATTEMPT'],
                repository=os.environ['GITHUB_REPOSITORY'],runner='ubuntu-24.04 native i386',
                patch_sha256=PATCH,loader_blob=LOADER,debug_patch_sha256=DEBUG_PATCH,signal_i386_blob=SIGNAL)
def safe_name(name):
    p=PurePosixPath(name)
    req(bool(p.parts) and name==str(p) and not p.is_absolute() and '..' not in p.parts and
        (p.parts[0]=='stage' or name in ('probe.exe','ntdll_test.exe','thread.c','manifest.json')),name)
    return p
def safe_link(name,target):
    req(bool(target) and not PurePosixPath(target).is_absolute(),target)
    path=posixpath.normpath(posixpath.join(posixpath.dirname(name),target))
    req(path=='stage' or path.startswith('stage/'),(name,target))
def normalize_archive_mode(info):
    # gettarinfo() carries full st_mode, including the file-type bits.
    # tarfile serializes only permission/special bits. The manifest must
    # record the exact serialized mode, not the raw st_mode.
    req(info is not None and not info.mode&0o6000,"unsafe tar source mode")
    info.mode=stat.S_IMODE(info.mode)
    return info.mode

def create(work,root):
    stage=work/'stage'
    req(stage.is_dir() and not stage.is_symlink(),'stage')
    req(not list(stage.rglob('x86_64-unix')),'mixed architecture')
    library,=stage.glob('usr/lib*/wine/i386-unix/ntdll.so')
    for p in (library,stage/'usr/bin/wine',stage/'usr/bin/wineserver'):
        req(p.is_file() and p.resolve(strict=True).is_relative_to(stage),p)
    req(sha(root/'patches/valve-kernel/0003-ntdll-limit-early-teb-call-to-x86-64.patch')==PATCH,'patch')
    req(git(root,'hash-object','dlls/ntdll/unix/loader.c')==LOADER,'loader')
    req(sha(root/'patches/valve-kernel/0004-ntdll-use-explicit-i386-debug-register-thread-data.patch')==DEBUG_PATCH,'debug patch')
    req(git(root,'hash-object','dlls/ntdll/unix/signal_i386.c')==SIGNAL,'native signal source')
    manifest=meta(root);manifest['entries']={}
    bundle=work/'bundle';bundle.mkdir()
    archive=bundle/'native-i386.tar.gz'
    files=[work/'probe.exe',work/'ntdll_test.exe',work/'thread.c']
    for p in files:req(p.is_file() and p.resolve(strict=True)==p and p.stat().st_size>0,p)
    with tarfile.open(archive,'x:gz',compresslevel=1,dereference=False) as tar:
        for p in [stage,*sorted(stage.rglob('*')),*files]:
            name=str(p.relative_to(work));safe_name(name)
            info=tar.gettarinfo(str(p),arcname=name)
            normalize_archive_mode(info)
            if info.islnk():
                # Installed hardlinks are materialized as independently hashed bytes.
                req(p.resolve(strict=True).is_relative_to(stage),name)
                info.type,info.size,info.linkname=tarfile.REGTYPE,p.stat().st_size,''
            info.uid=info.gid=info.mtime=0;info.uname=info.gname=''
            entry={'mode':info.mode}
            if info.isreg():
                entry.update(size=info.size,sha256=sha(p))
                with p.open('rb') as f:tar.addfile(info,f)
            elif info.issym():
                safe_link(name,info.linkname);req(p.resolve(strict=True).is_relative_to(stage),name)
                entry['symlink']=info.linkname;tar.addfile(info)
            else:req(info.isdir(),name);tar.addfile(info)
            manifest['entries'][name]=entry
        payload=json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()
        item=tarfile.TarInfo('manifest.json');item.size=len(payload);tar.addfile(item,io.BytesIO(payload))
    # Save only a closed archive's digest independently before verify. On
    # a failure the workflow may retain those bytes, explicitly UNSEALED.
    raw_digest=sha(archive)
    (work/'evidence'/'unsealed-archive.sha256').write_text(raw_digest+'  native-i386.tar.gz\n')
    verify(archive,meta(root))
    req(sha(archive)==raw_digest,'archive changed during verification')
    (bundle/'SHA256SUMS').write_text(raw_digest+'  native-i386.tar.gz\n')
    print('PRE_RUNTIME_ARCHIVE_SHA256',sha(archive))
def verify(archive,expected,extract=None):
    req(0<archive.stat().st_size<=650_000_000,'archive bound')
    with tarfile.open(archive,'r:gz') as tar:
        members=tar.getmembers();names=[m.name for m in members]
        req(bool(names) and len(names)==len(set(names)) and names[-1]=='manifest.json','duplicate or missing manifest')
        req(sum(m.size for m in members if m.isreg())<4*1024**3,'expanded bound')
        for m in members:
            safe_name(m.name);req(type(m.mode) is int and m.mode==stat.S_IMODE(m.mode) and not m.mode&0o6000,m.name)
            req(m.isreg() or m.isdir() or m.issym(),m.name)
            if m.issym():safe_link(m.name,m.linkname)
        raw=tar.extractfile(members[-1]);req(raw and members[-1].size<8_000_000,'manifest')
        manifest=json.load(raw)
        req(all(manifest.get(k)==v for k,v in expected.items()),'metadata')
        entries=manifest['entries'];req(set(entries)==set(names[:-1]),'entry set')
        for m in members[:-1]:
            e=entries[m.name];req(type(e['mode']) is int and e['mode']==stat.S_IMODE(e['mode']) and m.mode==e['mode'],m.name)
            if m.isreg():
                req(m.size==e['size'] and hashlib.file_digest(tar.extractfile(m),'sha256').hexdigest()==e['sha256'],m.name)
            elif m.issym():req(e['symlink']==m.linkname,m.name)
            else:req(set(e)=={'mode'},m.name)
        if extract is not None:
            req(not extract.exists(),'extract exists');extract.mkdir(mode=0o700)
            tar.extractall(extract,members=members[:-1],filter='data')
    return manifest
def consume(original,downloaded,dest,root):
    for b in (original,downloaded):
        req({p.name for p in b.iterdir()}=={'native-i386.tar.gz','SHA256SUMS'},'bundle')
        req(all(p.is_file() and not p.is_symlink() for p in b.iterdir()),'nonregular')
    sums=(original/'SHA256SUMS').read_text()
    req(sums==(downloaded/'SHA256SUMS').read_text(),'checksum disagreement')
    for b in (original,downloaded):req(sums==sha(b/'native-i386.tar.gz')+'  native-i386.tar.gz\n','archive checksum')
    m=verify(downloaded/'native-i386.tar.gz',meta(root),dest)
    (dest/'seal.json').write_text(json.dumps({k:v for k,v in m.items() if k!='entries'},sort_keys=True))
    print('NATIVE_SAME_RUN_ARCHIVE_SEAL_PASS',sums.split()[0])
if __name__=='__main__':
    if sys.argv[1]=='create' and len(sys.argv)==4:create(*map(lambda p:Path(p).resolve(),sys.argv[2:]))
    elif sys.argv[1]=='consume' and len(sys.argv)==6:consume(*map(lambda p:Path(p).resolve(),sys.argv[2:]))
    else:raise SystemExit('usage: archive.py create WORK ROOT | consume ORIGINAL DOWNLOADED DEST ROOT')
