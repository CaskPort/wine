"""Independent functional witness for registered background Raw Input."""
import re
def verify(app,xi,native,pointer,abi,mode,xtest_id):
    assert mode in ('inputsink','bgdefault')
    phases={};key=None;focus=[];other=[];away_focus=[];states=[];fg_marks={}
    for line in app.splitlines():
        x=line.split();assert x
        if x[0]=='PHASE':
            assert len(x)==4 and x[1] not in phases and x[3]=='0'
            assert len(states)>=2 and states[-2:]==[(int(x[2]),int(x[2]),0)]*2,('Wine foreground/focus state',x,states)
            states=[]
            key=x[1];phases[key]=[int(x[2]),[],[],[]]
        elif x[0]=='STATE':
            assert len(x)==5
            states.append(tuple(map(int,x[2:])))
        elif x[0]=='FOREGROUND':
            assert len(x)==3 and x[1]==key and key not in fg_marks
            fg_marks[key]=int(x[2])
        elif x[0] in ('RAW','RAW_CODE','LEGACY'):
            assert key is not None and len(x)==2
            phases[key][('RAW','RAW_CODE','LEGACY').index(x[0])+1].append(int(x[1]))
        elif x[0]=='FOCUS':
            focus.append(int(x[1]))
            if key=='AWAY':away_focus.append(int(x[1]))
        else:other.append(tuple(x))
    assert ('REGISTER',str(256 if mode=='inputsink' else 0)) in other
    assert ('READY',str(abi)) in other
    assert other[-3:]==[('REMOVE','1'),('DESTROY','1'),('EXIT','1')]
    assert not any(x[0]=='ERROR' for x in other)
    assert list(phases)==['BASE','FOREGROUND','AWAY','AWAY_END','BACK','TAIL']
    assert fg_marks=={k:int(k not in ('AWAY','AWAY_END')) for k in phases}
    assert any(focus[i:i+3]==[1,0,1] for i in range(len(focus)-2))
    assert phases['BASE']==[1,[],[],[]] and phases['TAIL']==[1,[],[],[]]
    assert phases['AWAY_END']==[0,[],[],[]] and 1 not in away_focus,('Wine regained focus while clicking native',away_focus)
    for k in ('FOREGROUND','BACK'):
        assert phases[k]==[1,[1,2],[0,0],[513,514]],(k,phases[k])
    # Actual native X11 client must receive exactly its two pairs, never XSendEvent.
    edges=[(int(b),d,int(s),int(ok)) for b,d,s,ok in re.findall(r'(?m)^NATIVE_BUTTON (\d+) (down|up) (\d+) (\d+)$',native)]
    assert 'NATIVE_READY' in native and 'NATIVE_FOCUS 1' in native
    assert edges==[(1,'down',0,1),(1,'up',0,1),(3,'down',0,1),(3,'up',0,1)],('native edges',edges)
    # Independent native root hit-test and focus around every transition.
    queries=[re.fullmatch(r"([A-Z0-9_-]+|[0-9]+-[a-z-]+) NATIVE_QUERY_OK (\d+) (-?\d+) (-?\d+) (\d+) (\d+) focus (\d+) active (\d+) root-child (\d+)",line)
             for line in pointer.splitlines()]
    assert all(queries)
    assert [m[1] for m in queries]==["AWAY_READY","1-before-down","1-after-down",
        "1-before-up","1-after-up","3-before-down","3-after-down","3-before-up",
        "3-after-up","AWAY_END"]
    assert len({tuple(m.groups()[1:]) for m in queries})==1
    assert all((int(m[5]),int(m[6]))==(150,150) and int(m[2])==int(m[7])==int(m[8]) and int(m[9])>0 for m in queries)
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
