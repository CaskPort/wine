"""Separate Wine-foreground fan-out from external-native foreground loss."""
import re
PHASES=('WINE_A','WINE_A_END','NATIVE','NATIVE_END','WINE_B','WINE_B_END')
ACTORS=('sink','default','receiver')
BUTTONS=[1,2,4,8,16,32]
LEGACY=[513,514,516,517,519,520]
EXPECTED_EDGES=[(b,d) for b in (1,3,2) for d in ('down','up')]
def require(ok,label):
    if not ok:raise AssertionError(label)

def parse_app(body,abi,name,receiver):
    phases={};key=None;state=[];foreground={};other=[];all_focus=[]
    for line in body.splitlines():
        v=line.split()
        require(bool(v),('empty observer row',name))
        if v[0]=='STATE':
            require(len(v)==6,('state',v));state.append(tuple(map(int,v[2:])))
        elif v[0]=='PHASE':
            require(len(v)==4 and v[1] not in phases and v[3]=='0',('phase',name,v))
            key=v[1];want=int(name=='receiver' and key.startswith('WINE'))
            global_hwnd=receiver if key.startswith('WINE') else 0
            actual_focus=int(v[2])
            require(actual_focus in (0,1) and (not want or actual_focus==1) and state[-2:]==[(actual_focus,want,0,global_hwnd)]*2,('phase focus identity',name,key,state))
            phases[key]=[[],[],[]];state=[]
        elif v[0]=='FOREGROUND':
            require(len(v)==3 and v[1]==key and v[1] not in foreground,('foreground',name,v))
            foreground[key]=int(v[2])
        elif v[0] in ('RAW','RAW_CODE','LEGACY'):
            require(key is not None and len(v)==2,('out-of-phase input',name,v))
            phases[key][('RAW','RAW_CODE','LEGACY').index(v[0])].append(int(v[1]))
        elif v[0]=='FOCUS':
            require(len(v)==2,('focus',v));all_focus.append((key,int(v[1])))
        else:other.append(tuple(v))
    require(list(phases)==list(PHASES),('phase inventory',name,list(phases)))
    require(foreground=={k:int(name=='receiver' and k.startswith('WINE')) for k in PHASES},('foreground inventory',name,foreground))
    require(('REGISTER',str(256 if name=='sink' else 0)) in other and ('READY',str(abi)) in other,('registration',name,other))
    require(other[-3:]==[('REMOVE','1'),('DESTROY','1'),('EXIT','1')],('cleanup',name,other))
    require(all(v[0] in ('REGISTER','READY','HWND','PID','REMOVE','DESTROY','EXIT') for v in other),('unexpected observer record',name,other))
    require(not any(name=='receiver' and k in ('WINE_A','WINE_B') and val==0 for k,val in all_focus),('receiver lost focus during stimuli',name,all_focus))
    return phases

def xi_edges(xi,source):
    found=[];ev=None;device=None
    for line in xi.splitlines():
        if 'EVENT type' in line:
            require(ev is None,'unfinished XI2 event')
            ev='down' if 'RawButtonPress' in line else 'up' if 'RawButtonRelease' in line else None
            device=None
        elif ev and (m:=re.search(r'device:\s*\d+\s*\((\d+)\)',line)):device=int(m[1])
        elif ev and (m:=re.search(r'detail:\s*(\d+)',line)):
            require(device==source,('wrong XTEST source',device,source));found.append((int(m[1]),ev));ev=None
    require(ev is None,'unfinished final XI2 event')
    return found

def verify(apps,xi,native,source,abi):
    require(set(apps)==set(ACTORS),'three process logs required')
    hwnds={};pids={}
    for name,body in apps.items():
        v=re.findall(r'(?m)^HWND (\d+)$',body)
        require(len(v)==1 and int(v[0])>0,('window handle',name,v));hwnds[name]=int(v[0])
        pid=re.findall(r'(?m)^PID (\d+)$',body)
        require(len(pid)==1 and int(pid[0])>0,('PID',name,pid));pids[name]=int(pid[0])
    require(len(set(hwnds.values()))==3,('distinct Win32 windows',hwnds))
    phases={n:parse_app(apps[n],abi,n,hwnds['receiver']) for n in ACTORS}
    require(xi_edges(xi,source)==EXPECTED_EDGES*3,('XI2 native source sequence',xi_edges(xi,source)))
    edges=[(int(b),d,int(s),int(ok)) for b,d,s,ok in re.findall(r'(?m)^NATIVE_BUTTON (\d+) (down|up) (\d+) (\d+)$',native)]
    require(edges==[(b,d,0,1) for b,d in EXPECTED_EDGES],('native client exact physical edges',edges))
    for n in ACTORS:
        for k in PHASES:
            if k.endswith('_END'):require(phases[n][k]==[[],[],[]],('late input',n,k,phases[n][k]))
    print('NATIVE_XTEST_STIMULUS_EXACT',abi,flush=True)
    results={}
    for k in ('WINE_A','WINE_B'):
        want={'sink':[BUTTONS,[1]*6,[]],'default':[[],[],[]],'receiver':[BUTTONS,[0]*6,LEGACY]}
        results[k]=all(phases[n][k]==want[n] for n in ACTORS)
        print('WINE_FOREGROUND_FANOUT_'+('PASS' if results[k] else 'FAIL'),abi,k,
              {n:phases[n][k] for n in ACTORS},flush=True)
    want={'sink':[BUTTONS,[1]*6,[]],'default':[[],[],[]],'receiver':[[],[],[]]}
    results['NATIVE']=all(phases[n]['NATIVE']==want[n] for n in ACTORS)
    print('NATIVE_EXTERNAL_INPUTSINK_'+('PASS' if results['NATIVE'] else 'FAIL'),abi,
          {n:phases[n]['NATIVE'] for n in ACTORS},flush=True)
    require(all(results.values()),('raw delivery mismatch',results))
    return results

def selftest():
    def synth(n,native_ok=True,dupe=False,wrong_code=False,late=False,wrong_global=False):
        hwnd={'sink':111,'default':222,'receiver':333}[n]
        s=[f'HWND {hwnd}',f'PID {hwnd+1000}',f'REGISTER {256 if n=="sink" else 0}','READY 32']
        for i,k in enumerate(PHASES):
            f=int(n=='receiver' and k.startswith('WINE'))
            glob=333 if k.startswith('WINE') else 0
            if wrong_global and n=='sink' and k=='NATIVE':glob=999
            s += [f'STATE {i*2} {f} {f} 0 {glob}',f'STATE {i*2+1} {f} {f} 0 {glob}',f'PHASE {k} {f} 0',f'FOREGROUND {k} {f}']
            if k in ('WINE_A','WINE_B') and n in ('sink','receiver') or k=='NATIVE' and n=='sink' and native_ok:
                for x in BUTTONS+([1] if dupe and k=='WINE_A' and n=='sink' else []):
                    s += [f'RAW {x}',f'RAW_CODE {int(n=="sink" and not wrong_code)}']
                if n=='receiver':s+=['LEGACY '+str(x) for x in LEGACY]
            if late and k=='NATIVE_END' and n=='sink':s+=['RAW 1','RAW_CODE 1']
        return '\n'.join(s+['REMOVE 1','DESTROY 1','EXIT 1'])
    xi='\n'.join('EVENT type '+('15 (RawButtonPress)' if d=='down' else '16 (RawButtonRelease)')+f'\n device: 2 (4)\n detail: {b}' for b,d in EXPECTED_EDGES*3)
    native='\n'.join(f'NATIVE_BUTTON {b} {d} 0 1' for b,d in EXPECTED_EDGES)
    verify({n:synth(n) for n in ACTORS},xi,native,4,32)
    for opts in ({'native_ok':False},{'dupe':True},{'wrong_code':True},{'late':True},{'wrong_global':True}):
        try:verify({n:synth(n,**opts) for n in ACTORS},xi,native,4,32)
        except AssertionError:pass
        else:raise AssertionError(('bad fixture accepted',opts))
    for badxi,badnative in ((xi.replace('(4)','(9)',1),native),(xi,native.replace('0 1','1 1',1)),(xi+'\nEVENT type 15 (RawButtonPress)',native)):
        try:verify({n:synth(n) for n in ACTORS},badxi,badnative,4,32)
        except AssertionError:pass
        else:raise AssertionError('bad native evidence accepted')
    print('FANOUT_ORACLE_SELFTEST_PASS 9 controls')
if __name__=='__main__':selftest()
