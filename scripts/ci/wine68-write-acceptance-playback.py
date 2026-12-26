#!/usr/bin/env python3
"""Run exact independent old playback fixtures; known red remains red, not skipped."""
import argparse,hashlib,json,os,shutil,sys,tempfile
from pathlib import Path

def replace_one(s,a,b):
    assert s.count(a)==1,a
    return s.replace(a,b)

def generate_volume(probes):
    c=(probes/'wasapi_terminal.c').read_text();p=(probes/'wasapi_terminal.py').read_text()
    assert hashlib.sha256(c.encode()).hexdigest()=='60d69407d45886b05b3047a1878b6319adb712799517fdcbfd227402293527f3'
    assert hashlib.sha256(p.encode()).hexdigest()=='20335c9f739efc2f7237a8f07085df36f37e18174b7f5af5f648a2c8423e476f'
    c=replace_one(c,'IAudioClient *client=NULL;IAudioRenderClient *render=NULL;IAudioClock *clock=NULL;',
        'IAudioClient *client=NULL;IAudioRenderClient *render=NULL;IAudioClock *clock=NULL;IAudioStreamVolume *volume=NULL;\n    float levels[2]={0.5f,0.25f},actual[2]={0};UINT32 channels=0;')
    c=replace_one(c,'    CHECK(IAudioClient_GetBufferSize(client,&buffer));',
        '    CHECK(IAudioClient_GetService(client,&IID_IAudioStreamVolume,(void**)&volume));\n'
        '    CHECK(IAudioStreamVolume_GetChannelCount(volume,&channels));\n'
        '    if(channels!=2)return 4;\n'
        '    CHECK(IAudioStreamVolume_SetAllVolumes(volume,2,levels));\n'
        '    CHECK(IAudioStreamVolume_GetAllVolumes(volume,2,actual));\n'
        '    if(actual[0]!=levels[0]||actual[1]!=levels[1])return 4;\n'
        '    puts("VOLUME channels=2 left=0.5 right=0.25");fflush(stdout);\n'
        '    CHECK(IAudioClient_GetBufferSize(client,&buffer));')
    c=replace_one(c,'    IAudioRenderClient_Release(render);IAudioClock_Release(clock);IAudioClient_Release(client);',
        '    IAudioStreamVolume_Release(volume);IAudioRenderClient_Release(render);IAudioClock_Release(clock);IAudioClient_Release(client);')
    p=replace_one(p,'import hashlib,json,os,re,subprocess as sp,sys,tempfile,time','import hashlib,json,os,re,subprocess as sp,sys,tempfile,time\nimport numpy as np')
    p=replace_one(p,'            (work/"stimulus.pcm").write_bytes(expected);trace.append("payload_sha256="+hashlib.sha256(expected).hexdigest())',
        '            (work/"stimulus.pcm").write_bytes(expected);trace.append("payload_sha256="+hashlib.sha256(expected).hexdigest())\n'
        '            expected=(np.frombuffer(expected,dtype="<i2").reshape(-1,2).astype(np.float32)*np.array([.5,.25],dtype=np.float32)).astype("<i2").tobytes()\n'
        '            require(hashlib.sha256(expected).hexdigest()=="e6f2ca95158bef2ae790e0bf0f263d83b41c6cd2e422fae624835c91f28384ac","scaled PCM fixture mismatch")\n'
        '            trace.append("expected_scaled_sha256="+hashlib.sha256(expected).hexdigest())')
    p=replace_one(p,'BASE/f"wasapi_terminal{bits}.exe"','BASE/f"volume_terminal{bits}.exe"')
    p=replace_one(p,'            m,line=pipe.line(rf"READY PE{bits}',
        '            _,line=pipe.line(r"VOLUME channels=2 left=0\\.5 right=0\\.25");trace.append(line)\n            m,line=pipe.line(rf"READY PE{bits}')
    (probes/'volume_terminal.c').write_text(c)
    (probes/'volume_terminal.py').write_text(p)

def run(probes,root):
    assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_REPOSITORY')=='CaskPort/wine' and root.resolve()==root
    sys.path.insert(0,str(probes))
    import capture,runtime_gate,tail_headers,force_headers,wasapi_terminal,volume_terminal
    from pathlib import Path
    result=root/'results';assert result.is_dir()
    outcomes={};reference=None
    def check():return not list(root.glob('audio-fixture.*'))
    def lane(name,call,prereq=True):
        trace=['lane='+name];value=None
        assert check(),'prior private lane not quiesced'
        if not prereq:
            trace.append('NOT_VERIFIED prerequisite_native_control_failed');passed=False;clean=True
        else:
            work=Path(tempfile.mkdtemp(dir=root,prefix='audio-fixture.'));(work/'unknown-lane-state').touch(exist_ok=False)
            try:value=call(work,trace);trace.append('PASS');passed=True
            except Exception as e:
                trace.append('NOT_VERIFIED reason='+(str(e) if type(e) is ValueError else type(e).__name__)[:160]);passed=False
            clean=capture.finish_lane(work,root)
            if not clean:trace.append('cleanup=UNKNOWN private_work_retained');passed=False
        (result/f'{name}.log').write_text('\n'.join(trace)+'\n')
        print('\n'.join(trace),flush=True)
        outcomes[name]={'pass':passed,'expected_terminal_red':False,'clean':clean}
        return value,passed,clean
    # Keep original independent regular and matched forced header suites unchanged.
    for label,mod in [('regular',tail_headers),('forced',force_headers),('direct',wasapi_terminal)]:
        if not check():break
        rc=mod.main();outcomes[label]={'rc':rc,'pass':rc==0,'clean':check()}
    if check():
        reference,rate_ok,_=lane('native-rate-gate',lambda w,t:runtime_gate.run_lane(0,'rate',root,w,t,None))
        for bits in (32,64):
            for mode in ('pause','reset','rate'):
                if not check():break
                lane(f'pe{bits}-{mode}-gate',lambda w,t,b=bits,m=mode:runtime_gate.run_lane(b,m,root,w,t,reference),mode!='rate' or rate_ok)
    # Run non-unity volume on the same protected, monitor-held actual route.
    volume_prereq=all((result/f'native-{m}-wasapi-terminal.log').is_file() and (result/f'native-{m}-wasapi-terminal.log').read_text().splitlines()[-1:] == ['PASS'] for m in wasapi_terminal.NATIVE)
    for bits in (32,64):
        if not check():break
        lane(f'pe{bits}-volume-hold',lambda w,t,b=bits:volume_terminal.run_pe(b,'monitor-hold',root,w,t),volume_prereq)
    # Independently classify every omitted or old known-red case; never turn a red into PASS.
    required={f'native-{m}-tail-headers.log' for m in tail_headers.NATIVE}|{f'pe{b}-{m}-tail-headers.log' for b,m in tail_headers.PE}
    required|={f'native-{m}-force-headers.log' for m in force_headers.NATIVE}|{f'pe{b}-{m}-force-headers.log' for b,m in force_headers.PE}
    required|={f'native-{m}-wasapi-terminal.log' for m in wasapi_terminal.NATIVE}|{f'pe{b}-{m}-wasapi-terminal.log' for b,m in wasapi_terminal.PE}
    required|={'native-rate-gate.log'}|{f'pe{b}-{m}-gate.log' for b in (32,64) for m in ('pause','reset','rate')}|{f'pe{b}-volume-hold.log' for b in (32,64)}
    old_red={f'pe{b}-{m}-force-headers.log' for b in (32,64) for m in ('single','event-single')}|{f'pe{b}-immediate-wasapi-terminal.log' for b in (32,64)}
    verdict={}
    for f in sorted(required):
        q=result/f
        if not q.is_file():state='MISSING'
        else:
            lines=q.read_text().splitlines()
            if lines and lines[-1]=='PASS':state='PASS'
            elif f in old_red and lines and lines[-1]=='NOT_VERIFIED reason=ordered active PCM mismatch' and any('single_missing_segment=tail' in l for l in lines) and 'prefix_cleanup=QUIESCED' in lines:state='HISTORICAL_EXPECTED_RED_REPRODUCED'
            else:state='NOT_VERIFIED'
        verdict[f]=state
    (result/'playback-summary.json').write_text(json.dumps({'groups':outcomes,'lanes':verdict,'historical_terminal_red':sorted(old_red),'terminal_clock_repair_claimed':False,'natural_wine_write_failure_proven':False,'all_lanes_clean':check()},sort_keys=True,indent=2)+'\n')
    # A new exact match is an observation only, not closure of historical clock issue.
    return 0 if check() and all(x=='PASS' for x in verdict.values()) and all(x['pass'] for x in outcomes.values()) else 2
if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('mode',choices=('generate','run'));a.add_argument('probes',type=Path);a.add_argument('root',type=Path,nargs='?');p=a.parse_args()
    if p.mode=='generate':generate_volume(p.probes)
    else:raise SystemExit(run(p.probes,p.root))
