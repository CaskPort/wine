import hashlib,io,json,zipfile
from pathlib import Path
OLD_SHA='4b13e24eb209a2d7be09ba03c99482521c45ffe1bc15ea83650e49bba7064ad8'
CRASH='wineserver crashed, please enable coredumps (ulimit -c unlimited) and restart.'
HIVES=('system.reg','user.reg','userdef.reg')

def verify(p):
    assert p.stat().st_size==5064441 and hashlib.sha256(p.read_bytes()).hexdigest()==OLD_SHA,'historical artifact seal'
    with zipfile.ZipFile(p) as outer:
        assert outer.namelist()==['prefix-evidence.zip']
        with zipfile.ZipFile(io.BytesIO(outer.read('prefix-evidence.zip'))) as z:
            out={}
            for name in ('old','new','old-flush-control','new-flush-control'):
                base=f'results/{name}/';status=json.loads(z.read(base+'status.json'))
                assert CRASH in z.read(base+'boot.log').decode()
                pre=json.loads(z.read(base+'top-before-shutdown.json'))['hives'];post=json.loads(z.read(base+'top-after-shutdown.json'))['hives']
                assert pre==dict.fromkeys(HIVES,'missing')
                assert post==dict.fromkeys(HIVES,'file' if name.endswith('control') else 'missing')
                assert status['success']==name.endswith('control')
                assert status['flush_control']==name.endswith('control')
                assert json.loads(z.read(base+'quiesced.json'))=={'normal_wait':True}
                assert status['error']==(None if name.endswith('control') else 'hive missing system.reg,user.reg,userdef.reg')
                out[name]=dict(status=status,boot_sigsegv_message=True,pre=pre,post=post,wait_observation='rc0 only')
            return out
