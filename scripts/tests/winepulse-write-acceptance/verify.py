#!/usr/bin/env python3
"""Verify actual old/candidate functions, local admission and real PA BADSTATE API.

Run only after all patchsets apply to the exact source. No Wine build or playback.
"""
import argparse
import hashlib
import os
from pathlib import Path
import resource
import shutil
import subprocess as sp
import tempfile

BASE=Path(__file__).resolve().parent
REPO=BASE.parents[2]
OLD='6c7be10e860b2c93065b760a22e58b8ef14f1e5e0ed3e17a43e26320cde4d317'
NEW='0ef2ba19e7de54d078a80826e903d011df5cd17036a460e59728ade256450d4a'
MULT='65f56e7c0f4e03c6ebd1c9282ae2b4f16a7f6b85126b38e3f10e4e5f7dff8c92'
PATCH='a18ccc36feff7758235cd48a4f8f8cf53681b36f5fa90c92ff91145caf5fdf04'
REL=Path('dlls/winepulse.drv/pulse.c')

def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def func(text,signature):
    a=text.index(signature)
    b=text.index('\n}\n',a)+3
    return text[a:b]+'\n'

def extract(old,fresh,mult,out):
    for label,text in [('old',old),('new',fresh)]:
        wb=func(text,'static int write_buffer(').replace('static int write_buffer(',f'static int {label}_write_buffer(')
        pw=func(text,'static void pulse_write(struct pulse_stream *stream)\n{').replace('static void pulse_write(',f'static void {label}_pulse_write(').replace('write_buffer(stream,',f'{label}_write_buffer(stream,')
        (out/f'{label}_write_buffer.inc').write_text(wb)
        (out/f'{label}_pulse_write.inc').write_text(pw)
    (out/'mult.inc').write_text(mult.read_text().replace('#include <windef.h>',''))
    (out/'silence.inc').write_text(func(old,'static void silence_buffer('))
    a=old.index('adv_bytes = min(stream->period_bytes,\n')
    b=old.index('stream->held_bytes -= adv_bytes;',a)+len('stream->held_bytes -= adv_bytes;')
    guard=old[a:b]
    assert guard in fresh  # dependency preserved, not merely successful transport
    (out/'timer_guard.inc').write_text('static void timer_guard(struct pulse_stream *stream)\n{\nUINT32 adv_bytes;\n'+guard+'\n}\n')
    for label,name in [('start','pulse_start'),('stop','pulse_stop'),('reset','pulse_reset'),('rate','pulse_set_sample_rate'),('release','pulse_release_stream')]:
        body=func(fresh,'static NTSTATUS '+name+'(')
        if label!='release': assert body==func(old,'static NTSTATUS '+name+'(')
        else:
            assert body==func(old,'static NTSTATUS '+name+'(').replace('    free(stream->peek_buffer);','    free(stream->peek_buffer);\n    free(stream->render_scratch);') or fresh==old
        if label=='start':body=body.replace('pulse_write(stream)','new_pulse_write(stream)')
        (out/f'{label}.inc').write_text(body)

def run(source,native,cc,sanitize):
    patch=REPO/'patches/winepulse-write-acceptance/0001-winepulse-retain-unaccepted-render-samples.patch'
    new=source/REL;m=source/'dlls/winepulse.drv/mult.h'
    assert digest(new)==NEW and digest(m)==MULT and digest(patch)==PATCH
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    with tempfile.TemporaryDirectory(prefix='winepulse-write-model.') as d:
        d=Path(d); old=d/REL;old.parent.mkdir(parents=True)
        shutil.copyfile(new,old)
        for args in (['--check','-R'],['-R']):sp.run(['git','apply',*args,str(patch)],cwd=d,check=True)
        assert digest(old)==OLD
        a=old.read_text();b=new.read_text()
        for name in ('test_write.c','native_write_validation.c'):shutil.copyfile(BASE/name,d/name)
        flags=['-std=c11','-O2','-Wall','-Wextra','-Werror']
        if sanitize:flags+=['-O1','-g','-fsanitize=address,undefined','-fno-omit-frame-pointer']
        extract(a,a,m,d)
        sp.run([cc,*flags,'-Wno-unused-function','test_write.c','-o','old-control'],cwd=d,check=True)
        sp.run([str(d/'old-control'),'old'],cwd=d,check=True)
        r=sp.run([str(d/'old-control')],cwd=d,stdout=sp.PIPE,stderr=sp.PIPE,text=True)
        assert r.returncode!=0 and 'new_failure_retry' in r.stderr and 's.pa_held_bytes==sizeof samples' in r.stderr
        print('OLD identical-source candidate test fails on first rejected write as expected',flush=True)
        extract(a,b,m,d)
        sp.run([cc,*flags,'test_write.c','-o','candidate'],cwd=d,check=True)
        sp.run([str(d/'candidate'),'old'],cwd=d,check=True)
        sp.run([str(d/'candidate')],cwd=d,check=True)
        if native:
            libs=sp.check_output(['pkg-config','--cflags','--libs','libpulse'],text=True).split()
            sp.run([cc,*flags,'native_write_validation.c','-o','native-api',*libs],cwd=d,check=True)
            # Unconnected libpulse context, no daemon/socket or real Wine environment.
            home=d/'home';home.mkdir(mode=0o700)
            sp.run([str(d/'native-api')],cwd=d,env={'PATH':'/usr/bin:/bin','HOME':str(home),'LC_ALL':'C'},check=True)
        print('PASS exact source extraction; no actual Wine playback result',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('--native',action='store_true');p.add_argument('--sanitize',action='store_true');p.add_argument('--cc',default=os.environ.get('CC','cc'));a=p.parse_args()
    run(a.source.resolve(),a.native,a.cc,a.sanitize)
