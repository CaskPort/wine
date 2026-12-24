"""Independent functional witness for registered background Raw Input."""
import re
def verify(app,xi,native,abi,mode,xtest_id):
    assert mode in ('inputsink','bgdefault')
    phases={};key=None;focus=[];other=[]
    for line in app.splitlines():
        x=line.split();assert x
        if x[0]=='PHASE':
            assert len(x)==4 and x[1] not in phases and x[3]=='0'
            key=x[1];phases[key]=[int(x[2]),[],[],[]]
        elif x[0] in ('RAW','RAW_CODE','LEGACY'):
            assert key is not None and len(x)==2
            phases[key][('RAW','RAW_CODE','LEGACY').index(x[0])+1].append(int(x[1]))
        elif x[0]=='FOCUS':focus.append(int(x[1]))
        else:other.append(tuple(x))
    assert ('REGISTER',str(256 if mode=='inputsink' else 0)) in other
    assert ('READY',str(abi)) in other
    assert other[-3:]==[('REMOVE','1'),('DESTROY','1'),('EXIT','1')]
    assert not any(x[0]=='ERROR' for x in other)
    assert list(phases)==['BASE','FOREGROUND','AWAY','BACK','TAIL']
    assert any(focus[i:i+3]==[1,0,1] for i in range(len(focus)-2))
    assert phases['BASE']==[1,[],[],[]] and phases['TAIL']==[1,[],[],[]]
    for k in ('FOREGROUND','BACK'):
        assert phases[k]==[1,[1,2],[0,0],[513,514]],(k,phases[k])
    # Actual native X11 client must receive exactly its two pairs, never XSendEvent.
    edges=[(int(b),d,int(s)) for b,d,s in re.findall(r'(?m)^NATIVE_BUTTON (\d+) (down|up) (\d+)$',native)]
    assert 'NATIVE_READY' in native and 'NATIVE_FOCUS 1' in native
    assert edges==[(1,'down',0),(1,'up',0),(3,'down',0),(3,'up',0)],('native edges',edges)
    expected=[(b,d) for b in (1,1,3,1) for d in ('down','up')]
    seen=[];ev=None;source=None
    for l in xi.splitlines():
        if 'EVENT type' in l:
            ev='down' if 'RawButtonPress' in l else 'up' if 'RawButtonRelease' in l else None
            source=None
        elif ev and (m:=re.search(r'device:\s*\d+\s*\((\d+)\)',l)):source=int(m[1])
        elif ev and (m:=re.search(r'detail:\s*(\d+)',l)):
            assert source==xtest_id,('XI2 source',source)
            seen.append((int(m[1]),ev));ev=None
    assert seen==expected,('XI2',seen)
    # Control has passed; background is evaluated separately and cannot be
    # relabeled as unsupported merely because Wine produces no WM_INPUT.
    print('FOREGROUND_CONTROL_PASS',abi,mode)
    print('NATIVE_BACKGROUND_CLICK_PASS',abi,mode)
    expect=[0,[1,2,4,8],[1,1,1,1],[]] if mode=='inputsink' else [0,[],[],[]]
    assert phases['AWAY']==expect,('background raw input',mode,phases['AWAY'],expect)
    print('BACKGROUND_INPUTSINK_PASS' if mode=='inputsink' else 'BACKGROUND_DEFAULT_NO_INPUT_PASS',abi,mode)
