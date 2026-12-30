#!/usr/bin/env python3
"""Replay #68 and #88 with the same independent stopped public COM clock fixture.
No Wine build, hardware-origin claim, capture change or terminal repair claim.
"""
import hashlib,importlib,json,os,re,sys,tempfile
from pathlib import Path
C_SHA='60d69407d45886b05b3047a1878b6319adb712799517fdcbfd227402293527f3'
P_SHA='20335c9f739efc2f7237a8f07085df36f37e18174b7f5af5f648a2c8423e476f'
C_PAIRS=[
  [
    "IAudioClient *client=NULL;IAudioRenderClient *render=NULL;IAudioClock *clock=NULL;",
    "IAudioClient *client=NULL;IAudioRenderClient *render=NULL;IAudioClock *clock=NULL;IAudioClock2 *clock2=NULL;"
  ],
  [
    "    CHECK(IAudioClient_GetBufferSize(client,&buffer));",
    "    CHECK(IAudioClock_QueryInterface(clock,&IID_IAudioClock2,(void**)&clock2));\n    CHECK(IAudioClient_GetBufferSize(client,&buffer));"
  ],
  [
    "    CHECK(IAudioClient_Stop(client));CHECK(IAudioClient_Reset(client));",
    "    CHECK(IAudioClient_Stop(client));\n    /* The monitor already witnessed the full ordered PCM. Query shared stream\n     * byte position and device frame position in alternating order while stopped.\n     * No timing/hardware origin assumption: same-rate virtual endpoint only. */\n    for(unsigned poll=0;poll<2;poll++)\n    {\n        UINT64 s0=0,d0=0,d1=0,s1=0;\n        if(poll)Sleep(120);\n        CHECK(IAudioClock_GetPosition(clock,&s0,NULL));\n        CHECK(IAudioClock2_GetDevicePosition(clock2,&d0,NULL));\n        CHECK(IAudioClock2_GetDevicePosition(clock2,&d1,NULL));\n        CHECK(IAudioClock_GetPosition(clock,&s1,NULL));\n        CHECK(IAudioClient_GetCurrentPadding(client,&pad));\n        printf(\"CLOCK_FROZEN poll=%u stream0=%llu device0=%llu device1=%llu stream1=%llu padding=%u\\n\",\n               poll,(unsigned long long)s0,(unsigned long long)d0,(unsigned long long)d1,(unsigned long long)s1,pad);fflush(stdout);\n    }\n    CHECK(IAudioClient_Reset(client));\n    {\n        UINT64 d0=1,d1=1,s=1;\n        CHECK(IAudioClock2_GetDevicePosition(clock2,&d0,NULL));\n        CHECK(IAudioClock_GetPosition(clock,&s,NULL));\n        CHECK(IAudioClock2_GetDevicePosition(clock2,&d1,NULL));\n        CHECK(IAudioClient_GetCurrentPadding(client,&pad));\n        printf(\"CLOCK_RESET stream=%llu device0=%llu device1=%llu padding=%u\\n\",\n               (unsigned long long)s,(unsigned long long)d0,(unsigned long long)d1,pad);fflush(stdout);\n    }"
  ],
  [
    "    IAudioRenderClient_Release(render);IAudioClock_Release(clock);IAudioClient_Release(client);",
    "    IAudioClock2_Release(clock2);IAudioRenderClient_Release(render);IAudioClock_Release(clock);IAudioClient_Release(client);"
  ]
]
P_PAIRS=[
  [
    "def run_pe(bits,mode,root,work,trace):\n    require(mode in (\"immediate\",\"monitor-hold\"),\"invalid direct WASAPI mode\")\n    wine=root/\"install68\";",
    "from clock_unit_replay import check_receipts\n\ndef run_pe(bits,mode,root,work,trace,role):\n    require(mode==\"monitor-hold\" and role in (\"old\",\"candidate\"),\"invalid clock-unit lane\")\n    wine=root/f\"install-{role}\";"
  ],
  [
    "BASE/f\"wasapi_terminal{bits}.exe\"",
    "BASE/f\"clock_terminal{bits}.exe\""
  ],
  [
    "            _,line=pipe.line(\"STOP_RESET_RELEASED bytes=0 padding=0\",10);trace.append(line)",
    "            frozen=[]\n            for poll in range(2):\n                m,line=pipe.line(r\"CLOCK_FROZEN poll=([0-9]+) stream0=([0-9]+) device0=([0-9]+) device1=([0-9]+) stream1=([0-9]+) padding=([0-9]+)\",10);trace.append(line)\n                frozen.append(tuple(map(int,m.groups())))\n            m,line=pipe.line(r\"CLOCK_RESET stream=([0-9]+) device0=([0-9]+) device1=([0-9]+) padding=([0-9]+)\",10);trace.append(line)\n            reset=tuple(map(int,m.groups()))\n            verdict=check_receipts(role,frozen,reset)\n            _,line=pipe.line(\"STOP_RESET_RELEASED bytes=0 padding=0\",10);trace.append(line)"
  ],
  [
    "            require(gate_ok,\"PE route/pause position mismatch\")",
    "            require(gate_ok,\"PE route/pause position mismatch\")\n            trace.append(verdict)"
  ],
  [
    "if __name__==\"__main__\":raise SystemExit(main())",
    "if __name__==\"__main__\":raise SystemExit(\"Use clock_unit_replay.py driver\")"
  ]
]

def require(ok,msg):
    if not ok: raise ValueError(msg)

def digest(data):return hashlib.sha256(data).hexdigest()
def replace_exact(content,pairs):
    for before,after in pairs:
        require(content.count(before)==1,'upstream fixture edit location differs')
        content=content.replace(before,after)
    return content

def make_sources(c,p):
    require(digest(c)==C_SHA and digest(p)==P_SHA,'exact independent observer hashes')
    c=replace_exact(c.decode('utf-8'),C_PAIRS)
    p=replace_exact(p.decode('utf-8'),P_PAIRS)
    require(p.count('\ndef main():')==1,'unexpected historical main')
    # Do not leave the historical lane driver callable with a changed signature.
    p=p.split('\ndef main():',1)[0]+'\n'
    return c,p

def generate(probes):
    c,p=make_sources((probes/'wasapi_terminal.c').read_bytes(),(probes/'wasapi_terminal.py').read_bytes())
    for name,body in [('clock_terminal.c',c),('clock_terminal.py',p)]:
        with (probes/name).open('x',encoding='utf-8',newline='\n') as f:f.write(body)
        print(name+' sha256='+digest(body.encode()),flush=True)

def check_receipts(role,frozen,reset):
    require(role in ('old','candidate'),'unknown expected role')
    device=576000 if role=='old' else 144000
    expected=[(i,576000,device,device,576000,0) for i in range(2)]
    require(frozen==expected,'stopped public stream/device sequence mismatch')
    require(reset==(0,0,0,0),'public reset stream/device/padding not zero')
    return 'BASELINE_WRONG_DEVICE_FRAMES_REPRODUCED' if role=='old' else 'PASS_MATCHED_RATE_PUBLIC_UNITS_ONLY'

def run(probes,root):
    require(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_REPOSITORY')=='CaskPort/wine','runner scope')
    require(root.resolve()==root and root==Path(os.environ['RUNNER_TEMP']) and root.is_dir(),'unsafe runner temp')
    require(probes.resolve()==probes and probes.is_dir(),'unsafe probes')
    sys.path.insert(0,str(probes))
    obs=importlib.import_module('clock_terminal')
    outcomes={}
    stop=False
    lanes=[('native','reference'),('native','force-prewarm')]+[(role,bits) for role in ('old','candidate') for bits in (32,64)]
    for role,mode in lanes:
        name=f'{role}-{mode}' if role=='native' else f'{role}-pe{mode}'
        trace=['lane='+name]
        verdict='NOT_VERIFIED'
        if stop or role!='native' and any(outcomes.get('native-'+control)!='PASS_NATIVE_PCM' for control in ('reference','force-prewarm')):
            trace.append('NOT_RUN prerequisite_or_cleanup_failed')
            verdict='NOT_RUN'
        else:
            work=Path(tempfile.mkdtemp(dir=root,prefix='audio-fixture.'))
            (work/'unknown-lane-state').touch(exist_ok=False)
            try:
                if role=='native':
                    obs.native_lane(mode,root,work,trace)
                    verdict='PASS_NATIVE_PCM'
                else:
                    obs.run_pe(mode,'monitor-hold',root,work,trace,role)
                    expected='BASELINE_WRONG_DEVICE_FRAMES_REPRODUCED' if role=='old' else 'PASS_MATCHED_RATE_PUBLIC_UNITS_ONLY'
                    require(trace.count(expected)==1 and trace.count('held_complete_before_stop=true')==1 and trace.count('prefix_cleanup=QUIESCED')==1,'independent held PCM or cleanup evidence missing')
                    verdict=expected
            except Exception as exc:
                trace.append('NOT_VERIFIED reason='+(str(exc) if type(exc) is ValueError else type(exc).__name__)[:160].replace('\n',' '))
                verdict='NOT_VERIFIED'
            if not obs.finish_lane(work,root):
                verdict='NOT_VERIFIED';trace.append('cleanup=UNKNOWN private_work_retained');stop=True
        outcomes[name]=verdict
        (root/'results'/f'{name}-clock.log').write_text('\n'.join(trace+['FINAL_VERDICT '+verdict])+'\n')
        print('\n'.join(trace+['FINAL_VERDICT '+verdict]),flush=True)
    expected={'native-reference':'PASS_NATIVE_PCM','native-force-prewarm':'PASS_NATIVE_PCM',**{f'old-pe{b}':'BASELINE_WRONG_DEVICE_FRAMES_REPRODUCED' for b in (32,64)},**{f'candidate-pe{b}':'PASS_MATCHED_RATE_PUBLIC_UNITS_ONLY' for b in (32,64)}}
    (root/'results'/'clock-summary.json').write_text(json.dumps({'observed':outcomes,'expected':expected,'clock_units_only':True,'terminal_capture_hardware_verdict':False},indent=2,sort_keys=True)+'\n')
    return 0 if outcomes==expected else 1
if __name__=='__main__':
    if sys.argv[1]=='generate' and len(sys.argv)==3:generate(Path(sys.argv[2]))
    elif sys.argv[1]=='run' and len(sys.argv)==4:raise SystemExit(run(*map(Path,sys.argv[2:])))
    else:raise SystemExit('usage: generate PROBES | run PROBES RUNNER_TEMP')
