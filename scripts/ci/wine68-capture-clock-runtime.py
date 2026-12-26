#!/usr/bin/env python3
"""Authenticated exact #68 baseline: public capture clock without release and independent loopback."""
import hashlib,json,os,re,subprocess as sp,sys,tempfile
from pathlib import Path

def run(bits,wine,probes,root,w,trace):
    from capture import halt,wait_for
    from metadata import inspect_metadata
    from oracle import require
    from rewind_capture import module_args,module_witness
    from runtime_gate import Pipe,signal,active
    from native_resume import alignment
    class CapturePipe(Pipe):
        def send(self,cmd):
            require(cmd=='GO','command scope');self.app.stdin.write(b'GO\n');self.app.stdin.flush()
    env=dict(os.environ,HOME=str(w),XDG_RUNTIME_DIR=str(w),XDG_CONFIG_HOME=str(w/'cfg'),PULSE_SERVER='unix:'+str(w/'pulse.sock'),WINEPREFIX=str(w/'prefix'),WINEDLLOVERRIDES='mscoree,mshtml=',WINEDEBUG='-all',WINELOADER=str(wine/'bin/wine'),WINESERVER=str(wine/'bin/wineserver'))
    for k in ('GH_TOKEN','GITHUB_TOKEN','PULSE_SOURCE','PULSE_SINK','PULSE_COOKIE','PULSE_RUNTIME_PATH','PULSE_CLIENTCONFIG','DBUS_SESSION_BUS_ADDRESS','LD_PRELOAD','CASKPORT_PA_TRACE','CASKPORT_TIMING_RECEIPT'):env.pop(k,None)
    def pactl(kind):return json.loads(sp.check_output(['pactl','-f','json','list',kind],env=env,timeout=3,stderr=sp.DEVNULL))
    def route(previous=None):
        rows=pactl('source-outputs');require(len(rows)==1 and rows[0]['source']==source,'unique capture on monitor')
        item=rows[0];pid=str(item.get('properties',{}).get('application.process.id',''))
        require(re.fullmatch(r'[1-9][0-9]*',pid),'capture PID')
        maps=Path(f'/proc/{pid}/maps').read_text();driver=(wine/'lib/wine/x86_64-unix/winepulse.so').resolve()
        require(any(line.endswith(' '+str(driver)) for line in maps.splitlines()),'sealed Wine capture driver')
        meta=inspect_metadata(item,True);require(meta['same_rate_s16_stereo']=='true','same capture rate and format')
        got=pid,item['index'];require(previous is None or previous==got,'same capture route')
        trace.append('capture sealed_winepulse=true '+' '.join(f'{k}={v}' for k,v in meta.items()));return got
    server=app=producer=pipe=None
    with (w/'debug.log').open('wb') as log:
        try:
            net=w/'pulse.sock';server=sp.Popen(['pulseaudio','--daemonize=no','--exit-idle-time=-1','--use-pid-file=no','--log-target=stderr','-n','--resample-method=trivial','-L',f'module-native-protocol-unix socket={net}','-L','module-null-sink '+module_args('disabled')],cwd=w,env=env,stdout=log,stderr=log)
            wait_for(net.is_socket,8,'private PA socket');wait_for(lambda:any(i['name']=='gate' for i in pactl('sinks')),6,'private virtual sink')
            sk,src=pactl('sinks'),pactl('sources');require(len(sk)==len(src)==1 and src[0]['name']=='gate.monitor','unique virtual capture source')
            sink=sk[0]['index'];source=src[0]['index'];trace.append(module_witness(pactl('modules'),'disabled'))
            sp.run(['pactl','set-default-source','gate.monitor'],env=env,check=True,timeout=5,stdout=log,stderr=log)
            require(sp.check_output(['pactl','get-default-source'],env=env,timeout=5).strip()==b'gate.monitor','source default')
            (w/'unknown-server-state').touch(exist_ok=False);reg=r'HKCU\Software\Wine\Drivers'
            sp.run([wine/'bin/wine','reg','add',reg,'/v','Audio','/d','pulse','/f'],cwd=w,env=env,stdout=log,stderr=log,timeout=95,check=True)
            v=sp.check_output([wine/'bin/wine','reg','query',reg,'/v','Audio'],cwd=w,env=env,stderr=log,timeout=20);require(re.search(rb'(?i)\bAudio\s+REG_SZ\s+pulse\s*$',v),'audio registry readback')
            require(not pactl('sink-inputs') and not pactl('source-outputs'),'no unrelated playback or capture')
            app=sp.Popen([wine/'bin/wine',root/f'capture-clock{bits}.exe'],cwd=w,env=env,stdin=sp.PIPE,stdout=sp.PIPE,stderr=log);pipe=CapturePipe(app)
            m,line=pipe.line(rf'READY PE{bits} freq=192000 buffer=([0-9]+) initial=0 initial_device=0');trace.append(line);buf=int(m[1]);idx=route();pipe.send('GO')
            m,line=pipe.line(r'UNRELEASED pad=([0-9]+) frames=([0-9]+) first=([0-9]+) second=([0-9]+) device0=([0-9]+) device1=([0-9]+) packet=([0-9]+) packet_qpc=([0-9]+) qpc0=([0-9]+) qpc1=([0-9]+)');trace.append(line)
            pad,frames,p0,p1,d0,d1,packet,pq,q0,q1=map(int,m.groups())
            require(0<frames<=pad<=buf and p0>=2**64-buf*4 and p0<=2**64-frames*4 and p1>=p0 and 0<pq and 0<q0<=q1,'exact unreleased negative-byte wrap not reproduced')
            trace.append('BASELINE_UNRELEASED_CAPTURE_CLOCK_WRAP_REPRODUCED')
            _,line=pipe.line('READING');trace.append(line)
            expected=signal(144000,11);require(hashlib.sha256(expected).hexdigest()=='3b7f1224f2f4077f43293ae63fb332cb710437eea9bcdffe80223c1863e4a453','exact stimulus');(w/'stimulus.pcm').write_bytes(expected)
            with (w/'stimulus.pcm').open('rb') as data:
                producer=sp.Popen(['pacat','--playback','--raw','--device=gate','--format=s16le','--rate=48000','--channels=2','--latency-msec=30'],cwd=w,env=env,stdin=data,stdout=log,stderr=log)
                def playback():
                    rows=pactl('sink-inputs');return rows if len(rows)==1 else []
                wait_for(playback,5,'native stimulus route');item=playback()[0]
                require(item['sink']==sink and str(item['properties'].get('application.process.id'))==str(producer.pid),'exact native producer identity')
                trace.append('native producer '+' '.join(f'{k}={x}' for k,x in inspect_metadata(item,True).items()))
                m,line=pipe.line(r'CAPTURED active=([0-9]+) total=([0-9]+)',18);trace.append(line);producer.wait(timeout=5);require(producer.returncode==0,'native producer exit')
            alignment((w/'captured.pcm').read_bytes(),expected,trace);trace.append('exact_capture_PCM=true')
            m,line=pipe.line(r'STOP_RESET stopped0=([0-9]+) stopped1=([0-9]+) device=([0-9]+) pad=([0-9]+) qpc0=([0-9]+) qpc1=([0-9]+) reset=([0-9]+)');trace.append(line)
            s0,s1,d,pad,q0,q1,reset=map(int,m.groups());require(s0==s1 and 0<pad<=buf and q0<=q1,'capture stopped control')
            trace.append('capture_stop_stable=true');trace.append('capture_reset_zero='+str(reset==0).lower())
            _,line=pipe.line(r'RESTART stream=([0-9]+) device=([0-9]+)');trace.append(line);app.wait(timeout=5);require(app.returncode==0,'probe exit');pipe.finish()
            trace.append('BASELINE_CAPTURE_WRAP_AND_CONTROLS_VERIFIED')
        finally:
            clean=True
            if pipe:pipe.close()
            for proc in (app,producer):
                try:halt(proc)
                except (OSError,sp.TimeoutExpired):clean=False
            marker=w/'unknown-server-state'
            if marker.exists() or marker.is_symlink():
                try:
                    q=sp.run([sys.executable,'-B',str(probes/'quiesce.py'),str(wine),str(w),str(w/'prefix'),str(w/'prefix-quiescence.log')],cwd=w,env=env,stdout=log,stderr=log,timeout=95);proved=q.returncode==0 and not marker.exists() and not marker.is_symlink()
                except (OSError,sp.TimeoutExpired):proved=False
                trace.append('prefix_cleanup='+('QUIESCED' if proved else 'UNKNOWN'));clean=clean and proved
            try:halt(server)
            except (OSError,sp.TimeoutExpired):clean=False
            if clean:(w/'unknown-lane-state').unlink()
            require(clean,'cleanup unknown')

def main():
    wine,probes,root=map(Path,sys.argv[1:]);assert root.resolve()==root and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_REPOSITORY')=='CaskPort/wine'
    sys.path.insert(0,str(probes));from capture import finish_lane
    ok=True
    for bits in (32,64):
        w=Path(tempfile.mkdtemp(dir=root,prefix='audio-fixture.'));(w/'unknown-lane-state').touch(exist_ok=False);trace=[f'lane=baseline-capture-pe{bits}']
        try:run(bits,wine,probes,root,w,trace)
        except Exception as e:trace.append('NOT_VERIFIED reason='+((str(e) if type(e) is ValueError else type(e).__name__)[:160]));ok=False
        safe=finish_lane(w,root);ok=ok and safe
        (root/'results'/f'capture-pe{bits}.log').write_text('\n'.join(trace)+'\n');print('\n'.join(trace),flush=True)
        if not safe:return 2
    return 0 if ok else 2
if __name__=='__main__':raise SystemExit(main())
