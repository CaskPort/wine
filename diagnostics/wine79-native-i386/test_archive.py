#!/usr/bin/env python3
import hashlib,io,json,os,stat,tarfile,tempfile
from pathlib import Path
from archive import verify, safe_name, safe_link, DEBUG_PATCH, SIGNAL, normalize_archive_mode
from runtime import check_thread
def build(p,defect=None):
    payload=b'native synthetic fixture'
    entry={'mode':0o644,'size':len(payload),'sha256':hashlib.sha256(payload).hexdigest()}
    manifest={'status':'PRE_RUNTIME_UNVERIFIED','head':'example','debug_patch_sha256':DEBUG_PATCH,'signal_i386_blob':SIGNAL,'entries':{'stage/file':entry}}
    if defect=='metadata':manifest['head']='wrong'
    if defect=='debug-patch':manifest['debug_patch_sha256']='0'*64
    if defect=='signal-source':manifest['signal_i386_blob']='0'*40
    if defect=='entry-sha':entry['sha256']='0'*64
    if defect=='mode-typebits':entry['mode']=0o100644
    if defect=='mode-drift':entry['mode']=0o600
    if defect=='mode-bool':entry['mode']=True
    if defect=='missing':manifest['entries']['stage/missing']=entry
    with tarfile.open(p,'w:gz') as t:
        m=tarfile.TarInfo('stage/file');m.size=len(payload);m.mode=0o644
        if defect=='setuid':m.mode=0o4644
        if defect=='setgid':m.mode=0o2644
        t.addfile(m,io.BytesIO(payload))
        if defect=='duplicate':t.addfile(m,io.BytesIO(payload))
        if defect in ('escape','absolute','hardlink','symlink'):
            m=tarfile.TarInfo({'escape':'stage/../bad','absolute':'/bad','hardlink':'stage/link','symlink':'stage/link'}[defect])
            if defect in ('hardlink','symlink'):
                m.type=tarfile.LNKTYPE if defect=='hardlink' else tarfile.SYMTYPE;m.linkname='../../bad'
            t.addfile(m)
        data=json.dumps(manifest).encode();m=tarfile.TarInfo('manifest.json');m.size=len(data);t.addfile(m,io.BytesIO(data))
with tempfile.TemporaryDirectory() as tmp:
    t=Path(tmp);p=t/'valid.tar.gz';build(p)
    m=verify(p,{'head':'example','debug_patch_sha256':DEBUG_PATCH,'signal_i386_blob':SIGNAL},t/'extract')
    assert (t/'extract/stage/file').read_bytes()==b'native synthetic fixture'
    assert m['status']=='PRE_RUNTIME_UNVERIFIED'
    for i,defect in enumerate(('metadata','entry-sha','missing','setuid','duplicate','escape','absolute','hardlink','symlink','debug-patch','signal-source','mode-typebits','mode-drift','mode-bool','setgid')):
        p=t/f'bad{i}.gz';build(p,defect)
        try:verify(p,{'head':'example','debug_patch_sha256':DEBUG_PATCH,'signal_i386_blob':SIGNAL},t/f'bad{i}')
        except (ValueError,KeyError,tarfile.TarError):assert not (t/f'bad{i}').exists()
        else:raise RuntimeError('false pass '+defect)
print('NATIVE_ARCHIVE_CONTROL_PASS 1+15 synthetic')
src='\n'.join(['ok( a, "Multiple threads have TEB");']*3)
out='\n'.join(f'thread.c:{i}: Test succeeded' for i in (1,2,3))+'\nntdll_test.exe:thread: 3 tests executed (0 marked as todo, 0 failures), 0 skipped.'
check_thread(src,out)
for bad in (out.replace('thread.c:2: Test succeeded',''),out.replace('0 failures','1 failures'),out.replace('0 skipped','1 skipped'),out+'\nTest failed: bad'):
    try:check_thread(src,bad)
    except RuntimeError:pass
    else:raise RuntimeError('false thread pass')
print('NATIVE_THREAD_ORACLE_PASS 1+4 synthetic')

# Actual POSIX stage root, directory and file under restrictive umask;
# compare full gettarinfo() st_mode to serialized header (old red), then
# use exact production mode normalization (new green). Include symlinks
# and sticky mode; group/other write bits must not disappear in archive
# metadata, although tarfile's separate extraction filter may restrict them.
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);old_umask=os.umask(0o077)
    try:
        stage=root/'stage';stage.mkdir()
        nested=stage/'nested';nested.mkdir();nested.chmod(0o1777)
        payload=nested/'file';payload.write_bytes(b'actual fixture');payload.chmod(0o664)
        link=stage/'link';link.symlink_to('nested/file')
    finally:os.umask(old_umask)
    entries={}
    for src in (stage,nested,payload,link):
        name=src.relative_to(root).as_posix()
        data=io.BytesIO()
        with tarfile.open(fileobj=data,mode='w',dereference=False) as tar:
            info=tar.gettarinfo(str(src),arcname=name)
            old=info.mode
            if info.isreg():
                with src.open('rb') as f:tar.addfile(info,f)
            else:tar.addfile(info)
        data.seek(0)
        with tarfile.open(fileobj=data,mode='r') as tar:
            read=tar.next()
            assert old==src.lstat().st_mode and old!=read.mode and stat.S_IMODE(old)==read.mode
        data=io.BytesIO()
        with tarfile.open(fileobj=data,mode='w',dereference=False) as tar:
            info=tar.gettarinfo(str(src),arcname=name)
            fixed=normalize_archive_mode(info)
            if info.isreg():
                with src.open('rb') as f:tar.addfile(info,f)
            else:tar.addfile(info)
        data.seek(0)
        with tarfile.open(fileobj=data,mode='r') as tar:
            read=tar.next()
            assert fixed==read.mode==stat.S_IMODE(src.lstat().st_mode)
            entries[name]=fixed
    assert entries=={'stage':0o700,'stage/nested':0o1777,'stage/nested/file':0o664,'stage/link':0o777},entries
    for source,mode in ((stage,0o2700),(payload,0o4644)):
        source.chmod(mode)
        with tarfile.open(fileobj=io.BytesIO(),mode='w',dereference=False) as tar:
            info=tar.gettarinfo(str(source),arcname=source.relative_to(root).as_posix())
            assert info.mode&0o6000
            try:normalize_archive_mode(info)
            except ValueError:pass
            else:raise AssertionError('setuid/setgid accepted')
print('NATIVE_ARCHIVE_POSIX_MODE_PASS 4 actual roundtrips + 2 actual unsafe-mode negatives')
