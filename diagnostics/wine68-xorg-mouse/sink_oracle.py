"""Independent functional witness for registered background Raw Input."""
import re
def verify(app,xi,native,pointer,abi,mode,xtest_id,activation=None,activation_reference=False):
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
    assert list(phases)==['BASE','FOREGROUND','AWAY','AWAY_END']+(['ACTIVATE','ACTIVATE_END'] if activation is not None else [])+['BACK','TAIL']
    assert fg_marks=={k:int(k not in ('AWAY','AWAY_END','ACTIVATE')) for k in phases}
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
    expected=[(b,d) for b in ((1,1,3,1,1) if activation is not None else (1,1,3,1)) for d in ('down','up')]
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
    if activation is not None:
        # Exact-once per edge across focus transfer. Don't dictate the RIM code
        # for the activation click: the two X11 streams can arrive in either order.
        a=phases['ACTIVATE']; end=phases['ACTIVATE_END']
        assert end==[1,[],[],[]],end
        assert a[0]==0 and len(a[1])==len(a[2]) and all(c in (0,1) for c in a[2]),a
        if mode=='inputsink':assert a[1]==[1,2],('activation sink raw exact-once',a)
        else:
            assert a[1] in ([],[1],[2],[1,2]) and all(c==0 for c in a[2]),('activation default raw',a)
        # Windows may consume an activating click; do not claim that difference
        # alone is a failure without a measured native Windows reference.
        assert a[3] in ([],[513],[514],[513,514]),('duplicate activation legacy',a)
        lines=activation.splitlines()
        assert len(lines)==4
        pattern=r'(before-down|after-down|after-up) NATIVE_HIT (\d+) (-?\d+) (-?\d+) (\d+) (\d+) focus (\d+) active (\d+) root-child (\d+)'
        hit=[re.fullmatch(pattern,l) for l in lines[:3]]
        assert all(hit) and [m[1] for m in hit]==['before-down','after-down','after-up']
        assert len({tuple(m.groups()[1:6])+(m[9],) for m in hit})==1,hit
        assert tuple(map(int,hit[0].groups()[4:6]))==(180,140)
        assert hit[0][7]==hit[0][8]==queries[0][2] and hit[0][2]!=hit[0][7]
        m=re.fullmatch(r'after-focus WINE_X11_WINDOW (\d+) override 0 viewable 1 parent \d+ input_hint -?\d+ take_focus [01] active \d+ focus \d+ within 1',lines[3])
        assert m and m[1]==hit[0][2]
        print('ACTIVATION_EXACT_ONCE_PASS',abi,mode,'raw',a[1],'code',a[2],'legacy',a[3])
    if activation_reference:
        # Reference archive only: distinguish the already measured INPUTSINK
        # background failure from the new activation-transition result.
        assert activation is not None and phases['AWAY']==[0,[],[],[]]
        print('ARCHIVED_BACKGROUND_REFERENCE_WITNESSED',abi,mode)
        return
    expect=[0,[1,2,4,8],[1,1,1,1],[]] if mode=='inputsink' else [0,[],[],[]]
    assert phases['AWAY']==expect,('background raw input',mode,phases['AWAY'],expect)
    print('BACKGROUND_INPUTSINK_PASS' if mode=='inputsink' else 'BACKGROUND_DEFAULT_NO_INPUT_PASS',abi,mode)
