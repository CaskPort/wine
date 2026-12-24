#!/usr/bin/env python3
import hashlib,io,json,tarfile,tempfile
from pathlib import Path
from archive import verify, safe_name, safe_link, DEBUG_PATCH, SIGNAL
from runtime import check_thread
def build(p,defect=None):
    payload=b'native synthetic fixture'
    entry={'mode':0o644,'size':len(payload),'sha256':hashlib.sha256(payload).hexdigest()}
    manifest={'status':'PRE_RUNTIME_UNVERIFIED','head':'example','debug_patch_sha256':DEBUG_PATCH,'signal_i386_blob':SIGNAL,'entries':{'stage/file':entry}}
    if defect=='metadata':manifest['head']='wrong'
    if defect=='debug-patch':manifest['debug_patch_sha256']='0'*64
    if defect=='signal-source':manifest['signal_i386_blob']='0'*40
    if defect=='entry-sha':entry['sha256']='0'*64
    if defect=='missing':manifest['entries']['stage/missing']=entry
    with tarfile.open(p,'w:gz') as t:
        m=tarfile.TarInfo('stage/file');m.size=len(payload);m.mode=0o644
        if defect=='setuid':m.mode=0o4644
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
    for i,defect in enumerate(('metadata','entry-sha','missing','setuid','duplicate','escape','absolute','hardlink','symlink','debug-patch','signal-source')):
        p=t/f'bad{i}.gz';build(p,defect)
        try:verify(p,{'head':'example','debug_patch_sha256':DEBUG_PATCH,'signal_i386_blob':SIGNAL},t/f'bad{i}')
        except (ValueError,KeyError,tarfile.TarError):assert not (t/f'bad{i}').exists()
        else:raise RuntimeError('false pass '+defect)
print('NATIVE_ARCHIVE_CONTROL_PASS 1+11 synthetic')
src='\n'.join(['ok( a, "Multiple threads have TEB");']*3)
out='\n'.join(f'thread.c:{i}: Test succeeded' for i in (1,2,3))+'\nntdll_test.exe:thread: 3 tests executed (0 marked as todo, 0 failures), 0 skipped.'
check_thread(src,out)
for bad in (out.replace('thread.c:2: Test succeeded',''),out.replace('0 failures','1 failures'),out.replace('0 skipped','1 skipped'),out+'\nTest failed: bad'):
    try:check_thread(src,bad)
    except RuntimeError:pass
    else:raise RuntimeError('false thread pass')
print('NATIVE_THREAD_ORACLE_PASS 1+4 synthetic')
