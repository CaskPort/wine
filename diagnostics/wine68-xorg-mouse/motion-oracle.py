"""Motion-only actual native source discriminator; uses the unchanged host identity oracle."""
import re
DELTAS=((23,11),(-19,13),(7,-21),(-11,-3))
PHASES=('WINE_A','NATIVE','WINE_B')
ACTORS=('sink','default','receiver')
def require(ok,label):
    if not ok:raise AssertionError(label)
def parse_motion_app(body):
    phase=None;out={k:[] for k in (*PHASES,*(p+'_END' for p in PHASES))};clean=[]
    for line in body.splitlines():
        v=line.split()
        if v and v[0]=='PHASE':phase=v[1]
        if v and v[0]=='RAW_MOTION':
            require(len(v)==5,('motion row',v))
            if phase is not None:
                require(phase in out,('unknown motion phase',phase))
                out[phase].append(tuple(map(int,v[1:])))
        else:clean.append(line)
    return '\n'.join(clean),out
def parse_monitor(body,source,key):
    rows=body.splitlines()
    require(rows and re.fullmatch(r'XI2_RAW_MOTION_READY 2 [1-9]\d*',rows[0]),('XI2 monitor negotiation',key,rows))
    events=[];devices=[]
    for line in rows[1:]:
        v=line.split()
        require(len(v)==7 and v[0]=='RAW_MOTION',('actual XI2 row',key,v))
        device,src,stamp,flags=map(int,v[1:5])
        require(src==source and device>0 and device!=source,('actual XTEST source/master',key,v,source))
        require(v[5].startswith('0=') and v[6].startswith('1='),('unexpected raw axes',key,v))
        values=(float(v[5][2:]),float(v[6][2:]))
        events.append((stamp,values));devices.append(device)
    require(len(set(devices))==1 and [v for _,v in events]==list(DELTAS),('actual XI2 relative deltas',key,events))
    require(all(0<((b[0]-a[0])&0xffffffff)<10000 for a,b in zip(events,events[1:])),('actual XI2 ordering',key,events))
def parse_sends(text):
    rows=text.splitlines();require(len(rows)==len(PHASES)*len(DELTAS),('native send count',rows))
    for i,line in enumerate(rows):
        v=line.split();key=PHASES[i//len(DELTAS)];delta=DELTAS[i%len(DELTAS)]
        require(len(v)==8 and v[:2]==[key,'XTEST_RELATIVE_SENT'],('native send identity',v,key))
        dx,dy,bx,by,ax,ay=map(int,v[2:])
        require((dx,dy)==delta and (ax-bx)*dx>0 and (ay-by)*dy>0,('native pointer movement',v))
def verify(apps,monitors,sends,source,abi,host_oracle):
    require(set(apps)==set(ACTORS) and set(monitors)==set(PHASES),'all independent observers and monitors required')
    hwnds={};pids={};motion={};clean={}
    for name,body in apps.items():
        for field,table in (('HWND',hwnds),('PID',pids)):
            v=re.findall(r'(?m)^'+field+r' (\d+)$',body)
            require(len(v)==1 and int(v[0])>0,('identity',name,field,v));table[name]=int(v[0])
        clean[name],motion[name]=parse_motion_app(body)
    require(len(set(hwnds.values()))==len(set(pids.values()))==3,'distinct observer identities')
    meta={}
    for name in ACTORS:
        phase_buttons,meta[name]=host_oracle.parse_app(clean[name],abi,name,hwnds,pids)
        require(all(v==[[],[],[]] for v in phase_buttons.values()),('unexpected button/legacy',name,phase_buttons))
    for key in PHASES:
        for phase in (key,key+'_END'):
            require(all(meta[name][phase]==meta['sink'][phase] for name in ACTORS),('cross-observer host disagreement',phase))
        require(meta['sink'][key]==meta['sink'][key+'_END'],('host changed during relative motion',key))
    require(meta['sink']['NATIVE'][0]=='NATIVE_DESKTOP_HOST',('expected actual desktop host, not null',meta['sink']['NATIVE']))
    for key in PHASES:parse_monitor(monitors[key],source,key)
    parse_sends(sends)
    print('X11_NATIVE_RELATIVE_STIMULUS_EXACT',abi,flush=True)
    for key in PHASES:
        for name in ACTORS:
            require(not motion[name][key+'_END'],('late relative motion',key,name,motion[name][key+'_END']))
    results={}
    for key in PHASES:
        want={'sink':[(x,y,1,0) for x,y in DELTAS],'default':[],
              'receiver':[(x,y,0,0) for x,y in DELTAS] if key.startswith('WINE') else []}
        results[key]=all(motion[name][key]==want[name] for name in ACTORS)
        print(('NATIVE_DESKTOP_RAW_MOTION_' if key=='NATIVE' else 'WINE_FOREGROUND_RAW_MOTION_')+
              ('PASS' if results[key] else 'FAIL'),abi,key,meta['sink'][key][0],
              {name:motion[name][key] for name in ACTORS},flush=True)
    require(all(results.values()),('relative motion delivery mismatch',results))
    return results

def selftest(host_oracle):
    winclass=host_oracle.RECEIVER_CLASS;deskclass=host_oracle.DESKTOP_CLASS
    def synth(name,loss=False,dupe=False,wrongcode=False,late=False):
        hwnd={'sink':111,'default':222,'receiver':333}[name]
        s=[f'HWND {hwnd}',f'PID {hwnd+1000}',f'REGISTER {256 if name=="sink" else 0}','READY 32']
        for i,key in enumerate(host_oracle.PHASES):
            wine=key.startswith('WINE');focus=int(wine and name=='receiver')
            glob,fp,ft,fc=(333,1333,3334,winclass) if wine else (444,4444,4445,deskclass)
            for probe in (i*2,i*2+1):
                s += [f'STATE {probe} {focus} {focus} 0 {glob}',
                      f'HOST {probe} {glob} 444 444 {fp} {ft} 1 1 {fc} 4444 4445 1 {deskclass} 1']
            s += [f'PHASE {key} {focus} 0',f'FOREGROUND {key} {focus}']
            if key in PHASES and ((name=='sink' and not(loss and key=='NATIVE')) or (wine and name=='receiver')):
                for x,y in DELTAS+((23,11),) if dupe and key=='NATIVE' and name=='sink' else DELTAS:
                    s.append(f'RAW_MOTION {x} {y} {int(name=="sink" and not wrongcode)} 0')
            if late and key=='NATIVE_END' and name=='sink':s.append('RAW_MOTION 23 11 1 0')
        return '\n'.join(s+['REMOVE 1','DESTROY 1','EXIT 1'])
    rows='XI2_RAW_MOTION_READY 2 2\n'+'\n'.join(f'RAW_MOTION 2 4 {100+i*100} 0 0={x} 1={y}' for i,(x,y) in enumerate(DELTAS))
    monitors={k:rows for k in PHASES}
    sends='\n'.join(f'{k} XTEST_RELATIVE_SENT {x} {y} 200 200 {200+x} {200+y}' for k in PHASES for x,y in DELTAS)
    verify({n:synth(n) for n in ACTORS},monitors,sends,4,32,host_oracle)
    for opts in ({'loss':True},{'dupe':True},{'wrongcode':True},{'late':True}):
        try:verify({n:synth(n,**opts) for n in ACTORS},monitors,sends,4,32,host_oracle)
        except AssertionError:pass
        else:raise AssertionError(('bad motion fixture accepted',opts))
    for bad in (rows.replace('2 4','2 9',1),rows.replace('0=23','0=99',1),rows+'\nRAW_MOTION 2 4 800 0 0=23 1=11'):
        try:verify({n:synth(n) for n in ACTORS},monitors|{'NATIVE':bad},sends,4,32,host_oracle)
        except AssertionError:pass
        else:raise AssertionError('bad native monitor accepted')
    print('RAW_MOTION_ORACLE_SELFTEST_PASS 8 controls')
if __name__=='__main__':
    import importlib.util
    from pathlib import Path
    p=Path(__file__).resolve().with_name('fanout-oracle.py')
    spec=importlib.util.spec_from_file_location('fanout_oracle',p)
    host=importlib.util.module_from_spec(spec);spec.loader.exec_module(host)
    selftest(host)
