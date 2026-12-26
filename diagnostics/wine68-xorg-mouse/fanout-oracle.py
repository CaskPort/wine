"""Separate Wine-foreground fan-out from external-native foreground loss."""
import re
PHASES=('WINE_A','WINE_A_END','NATIVE','NATIVE_END','WINE_B','WINE_B_END')
ACTORS=('sink','default','receiver')
BUTTONS=[1,2,4,8,16,32]
LEGACY=[513,514,516,517,519,520]
EXPECTED_EDGES=[(b,d) for b in (1,3,2) for d in ('down','up')]
def require(ok,label):
    if not ok:raise AssertionError(label)

DESKTOP_CLASS='#32769'.encode().hex()
RECEIVER_CLASS='Proton18InputProbe'.encode().hex()

def parse_host(v):
    require(len(v)==15 and v[0]=='HOST',('host metadata',v))
    # fg, desktop, shell, fg PID/TID, valid/visible, class,
    # desktop PID/TID, visible/class, foreground+desktop stable sample.
    require(all(re.fullmatch(r'(?:[0-9a-f]{2})+|-',v[i]) for i in (9,13)),('host class encoding',v))
    return tuple(int(x) if i not in (7,11) else x for i,x in enumerate(v[2:]))

def classify_host(state,host,key,actor,hwnds,pids):
    (fg,desktop,shell,fp,ft,fvalid,fvisible,fclass,dp,dt,dvisible,dclass,stable)=host
    focus,is_fg,buttons,global_hwnd=state
    want=int(actor=='receiver' and key.startswith('WINE'))
    require(focus in (0,1) and (not want or focus==1) and is_fg==want and buttons==0 and fg==global_hwnd,
            ('observer focus/buttons identity',key,actor,state,host))
    require(stable==1 and desktop>0 and desktop not in hwnds.values() and dp>0 and dt>0 and dp not in pids.values()
            and dclass==DESKTOP_CLASS and dvisible==1,('desktop identity',key,actor,host))
    if key.startswith('WINE'):
        require(fg==hwnds['receiver'] and fp==pids['receiver'] and ft>0 and fvalid==fvisible==1
                and fclass==RECEIVER_CLASS,('foreground receiver identity',key,actor,host))
        return 'WINE_RECEIVER'
    if fg==0:
        require(fp==ft==fvalid==fvisible==0 and fclass=='-',('null foreground metadata',key,actor,host))
        return 'NATIVE_NULL_HOST'
    # Source maps unrelated X11 foreground to exact Win32 desktop. Do not
    # accept arbitrary nonzero (even a shell window) or a stale observer.
    require(fg==desktop and fp==dp and ft==dt and fvalid==fvisible==1 and fclass==dclass==DESKTOP_CLASS,
            ('not exact foreground desktop host',key,actor,host))
    return 'NATIVE_DESKTOP_HOST'

def parse_app(body,abi,name,hwnds,pids):
    phases={};key=None;state=[];foreground={};other=[];all_focus=[];hosts={};seen_state=set();phase_hosts={}
    for line in body.splitlines():
        v=line.split()
        require(bool(v),('empty observer row',name))
        if v[0]=='STATE':
            require(len(v)==6 and v[1] not in seen_state,('state',v))
            seen_state.add(v[1]);state.append((v[1],tuple(map(int,v[2:]))))
        elif v[0]=='HOST':
            require(v[1] in seen_state and v[1] not in hosts,('host/probe id',v))
            hosts[v[1]]=parse_host(v)
        elif v[0]=='PHASE':
            require(len(v)==4 and v[1] not in phases and v[3]=='0',('phase',name,v))
            key=v[1];actual_focus=int(v[2])
            require(len(state)>=2 and state[-2][1]==state[-1][1] and state[-1][1][0]==actual_focus
                    and all(probe in hosts for probe,_ in state[-2:]),('phase paired focus identity',name,key,state))
            first,last=state[-2:]
            require(hosts[first[0]]==hosts[last[0]],('unstable paired host identity',name,key))
            metadata=hosts[last[0]]
            phase_hosts[key]=(classify_host(last[1],metadata,key,name,hwnds,pids),metadata)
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
    require(set(hosts)==seen_state,('unpaired host/probe inventory',name))
    require(list(phases)==list(PHASES),('phase inventory',name,list(phases)))
    require(foreground=={k:int(name=='receiver' and k.startswith('WINE')) for k in PHASES},('foreground inventory',name,foreground))
    require(('REGISTER',str(256 if name=='sink' else 0)) in other and ('READY',str(abi)) in other,('registration',name,other))
    require(other[-3:]==[('REMOVE','1'),('DESTROY','1'),('EXIT','1')],('cleanup',name,other))
    require(all(v[0] in ('REGISTER','READY','HWND','PID','REMOVE','DESTROY','EXIT') for v in other),('unexpected observer record',name,other))
    require(not any(name=='receiver' and k in ('WINE_A','WINE_B') and val==0 for k,val in all_focus),('receiver lost focus during stimuli',name,all_focus))
    return phases,phase_hosts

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
    require(len(set(hwnds.values()))==len(set(pids.values()))==3,('distinct windows/processes',hwnds,pids))
    observations={n:parse_app(apps[n],abi,n,hwnds,pids) for n in ACTORS}
    phases={n:observations[n][0] for n in ACTORS}
    host_meta={n:observations[n][1] for n in ACTORS}
    for k in PHASES:
        require(all(host_meta[n][k]==host_meta['sink'][k] for n in ACTORS),('observer disagreement on actual host identity',k,host_meta))
    for k in ('WINE_A','NATIVE','WINE_B'):
        require(host_meta['sink'][k]==host_meta['sink'][k+'_END'],('host identity changed across stimuli',k,host_meta['sink']))
    category,identity=host_meta['sink']['NATIVE']
    print('NATIVE_HOST_CLASSIFICATION',abi,category,identity,flush=True)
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
          category,{n:phases[n]['NATIVE'] for n in ACTORS},flush=True)
    require(all(results.values()),('raw delivery mismatch',results))
    return results

def selftest():
    def synth(n,native_ok=True,dupe=False,wrong_code=False,late=False,wrong_global=False,
              desktop_host=False,bad_desktop_class=False,bad_desktop_pid=False,bad_tid=False,
              stale_observer=False,shell_only=False,unstable=False,missing_host=False,host_change=False,
              disagree=False,desktop_hidden=False):
        hwnd={'sink':111,'default':222,'receiver':333}[n]
        s=[f'HWND {hwnd}',f'PID {hwnd+1000}',f'REGISTER {256 if n=="sink" else 0}','READY 32']
        for i,k in enumerate(PHASES):
            f=int(n=='receiver' and k.startswith('WINE'))
            desk,dp,dt=444,4444,4445;dc=DESKTOP_CLASS;dv=1
            glob=333 if k.startswith('WINE') else (desk if desktop_host else 0)
            if host_change and k=='NATIVE_END':glob=0 if desktop_host else desk
            if disagree and n=='default' and k.startswith('NATIVE'):glob=0 if desktop_host else desk
            if wrong_global and n=='sink' and k=='NATIVE':glob=999
            if stale_observer and n=='sink' and k=='NATIVE':glob=333
            if shell_only and n=='sink' and k=='NATIVE':glob=555
            if bad_desktop_class and k=='NATIVE':dc='616263'
            if bad_desktop_pid and k=='NATIVE':dp=1111
            if desktop_hidden and k=='NATIVE':dv=0
            if glob==0:fp=ft=valid=vis=0;fc='-'
            elif glob==desk:fp,ft,valid,vis,fc=dp,dt,1,dv,dc
            elif glob==333:fp,ft,valid,vis,fc=1333,3334,1,1,RECEIVER_CLASS
            else:fp,ft,valid,vis,fc=9999,9998,1,1,'616263'
            if bad_tid and k=='NATIVE':ft+=1
            stable=int(not(unstable and k=='NATIVE'))
            for probe in (i*2,i*2+1):
                s.append(f'STATE {probe} {f} {f} 0 {glob}')
                if not(missing_host and k=='NATIVE' and probe==i*2):
                    s.append(f'HOST {probe} {glob} {desk} 555 {fp} {ft} {valid} {vis} {fc} {dp} {dt} {dv} {dc} {stable}')
            s += [f'PHASE {k} {f} 0',f'FOREGROUND {k} {f}']
            if k in ('WINE_A','WINE_B') and n in ('sink','receiver') or k=='NATIVE' and n=='sink' and native_ok:
                for x in BUTTONS+([1] if dupe and k=='WINE_A' and n=='sink' else []):
                    s += [f'RAW {x}',f'RAW_CODE {int(n=="sink" and not wrong_code)}']
                if n=='receiver':s+=['LEGACY '+str(x) for x in LEGACY]
            if late and k=='NATIVE_END' and n=='sink':s+=['RAW 1','RAW_CODE 1']
        return '\n'.join(s+['REMOVE 1','DESTROY 1','EXIT 1'])
    xi='\n'.join('EVENT type '+('15 (RawButtonPress)' if d=='down' else '16 (RawButtonRelease)')+f'\n device: 2 (4)\n detail: {b}' for b,d in EXPECTED_EDGES*3)
    native='\n'.join(f'NATIVE_BUTTON {b} {d} 0 1' for b,d in EXPECTED_EDGES)
    verify({n:synth(n) for n in ACTORS},xi,native,4,32)
    verify({n:synth(n,desktop_host=True) for n in ACTORS},xi,native,4,32)
    for opts in ({'native_ok':False},{'dupe':True},{'wrong_code':True},{'late':True},{'wrong_global':True},
                 {'desktop_host':True,'bad_desktop_class':True},{'desktop_host':True,'bad_desktop_pid':True},
                 {'desktop_host':True,'bad_tid':True},{'desktop_host':True,'stale_observer':True},
                 {'desktop_host':True,'shell_only':True},{'desktop_host':True,'unstable':True},
                 {'desktop_host':True,'missing_host':True},{'desktop_host':True,'host_change':True},
                 {'desktop_host':True,'disagree':True},{'desktop_host':True,'desktop_hidden':True}):
        try:verify({n:synth(n,**opts) for n in ACTORS},xi,native,4,32)
        except AssertionError:pass
        else:raise AssertionError(('bad fixture accepted',opts))
    for badxi,badnative in ((xi.replace('(4)','(9)',1),native),(xi,native.replace('0 1','1 1',1)),(xi+'\nEVENT type 15 (RawButtonPress)',native)):
        try:verify({n:synth(n) for n in ACTORS},badxi,badnative,4,32)
        except AssertionError:pass
        else:raise AssertionError('bad native evidence accepted')
    print('FANOUT_ORACLE_SELFTEST_PASS 20 controls')
if __name__=='__main__':selftest()
