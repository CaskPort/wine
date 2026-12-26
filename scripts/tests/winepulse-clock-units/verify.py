#!/usr/bin/env python3
"""Actual Wine clock unit source regression; no device clock or playback claim."""
import argparse,hashlib,os,resource,shutil,subprocess as sp,tempfile
from pathlib import Path
BASE=Path(__file__).resolve().parent;REPO=BASE.parents[2]
OLD='8f472b3356118fd97d661b91fffb9a0e8755c10f4fa8640f800e81ee7b219f95'
NEW='2620e1082eda22190d0adba88c8422269fc832c1a9ad2c8fa8e2ab09c4df4842'
PATCH='5069f04ce7a5688c910f8a80d7b3c89c3c46bc4e7a1f7964b49462abc9e8465f'
CLIENT='6947e694f86591da53e47408712fe7f37158e858188e48fab5f767923e969cea'
WAVE='6e33bb09d4d224c74dd950f8a5b5c4e56d9dc550b327f554292223ac6d6223d9'
REL=Path('dlls/winepulse.drv/pulse.c')
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def func(s,sig):a=s.index(sig);return s[a:s.index('\n}\n',a)+3]+'\n'
def extract(a,b,d):
    for n,s in [('old',a),('new',b)]:
        (d/f'{n}.inc').write_text(func(s,'static NTSTATUS pulse_get_position(').replace('pulse_get_position(',n+'_position('))
    f=func(a,'static NTSTATUS pulse_get_frequency(');assert f==func(b,'static NTSTATUS pulse_get_frequency(');(d/'frequency.inc').write_text(f)
    valid=func(a,'static BOOL pulse_stream_valid(struct pulse_stream *stream)\n{');assert valid==func(b,'static BOOL pulse_stream_valid(struct pulse_stream *stream)\n{');(d/'valid.inc').write_text(valid)
def run(src,cc):
    new=src/REL;client=src/'dlls/mmdevapi/client.c';wave=src/'dlls/winmm/waveform.c';patch=REPO/'patches/winepulse-clock-units/0001-winepulse-clamp-clock-before-unit-conversion.patch'
    assert sha(new)==NEW and sha(patch)==PATCH and sha(client)==CLIENT and sha(wave)==WAVE
    c=client.read_text();w=wave.read_text()
    assert 'params.device  = FALSE;' in func(c,'static HRESULT WINAPI clock_GetPosition(')
    assert 'params.device  = TRUE;' in func(c,'static HRESULT WINAPI clock2_GetDevicePosition(')
    assert 'IAudioClock_GetPosition(device->clock, &clock_pos, NULL)' in func(w,'static WAVEHDR *WOD_MarkDoneHeaders(')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    with tempfile.TemporaryDirectory(prefix='winepulse-clock-unit.') as tmp:
        d=Path(tmp);old=d/REL;old.parent.mkdir(parents=True);shutil.copyfile(new,old)
        sp.run(['git','apply','--check','-R',str(patch)],cwd=d,check=True);sp.run(['git','apply','-R',str(patch)],cwd=d,check=True)
        assert sha(old)==OLD;a=old.read_text();b=new.read_text();shutil.copyfile(BASE/'test_clock.c',d/'test_clock.c')
        for f in ('pulse_stop','pulse_reset','pulse_set_sample_rate','pulse_start','pulse_create_stream','pulse_get_current_padding'):
            # These are exact unchanged in the isolated candidate. Lifecycle assignments are exercised as model input.
            assert func(a,'static NTSTATUS '+f+'(')==func(b,'static NTSTATUS '+f+'(')
        assert 'stream->clock_lastpos = stream->clock_written = 0;' in func(a,'static NTSTATUS pulse_reset(')
        assert 'stream->clock_lastpos = stream->clock_written = 0;' in func(a,'static NTSTATUS pulse_set_sample_rate(')
        assert 'stream->share == AUDCLNT_SHAREMODE_EXCLUSIVE' not in func(a,'static NTSTATUS pulse_stop(')
        extract(a,a,d)
        flags=[cc,'-std=c11','-O2','-Wall','-Wextra','-Werror','-Wno-sign-compare','test_clock.c','-o']
        sp.run(flags+['old-control'],cwd=d,check=True);sp.run([str(d/'old-control'),'old'],cwd=d,check=True)
        r=sp.run([str(d/'old-control')],cwd=d,stdout=sp.PIPE,stderr=sp.PIPE,text=True)
        assert r.returncode!=0 and 'interleave' in r.stderr and 'pos(new_position,&s,1)==800' in r.stderr
        extract(a,b,d);sp.run(flags+['candidate'],cwd=d,check=True);sp.run([str(d/'candidate'),'old'],cwd=d,check=True);sp.run([str(d/'candidate')],cwd=d,check=True)
    print('PASS isolated clock unit regression, no hardware position or terminal repair claim')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source',type=Path);p.add_argument('--cc',default=os.environ.get('CC','cc'));a=p.parse_args();run(a.source.resolve(),a.cc)
