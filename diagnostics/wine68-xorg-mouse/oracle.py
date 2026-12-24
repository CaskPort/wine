import re,sys
from pathlib import Path
# XTEST buttons 1 left, 2 middle, 3 right; Win32 separate raw button bits and messages.
pairs={1:((1,2),(513,514)),2:((16,32),(519,520)),3:((4,8),(516,517))}
def verify(lines,xi,trace,abi,mode,xtest_id):
    state={}; focus=[]; global_events=[]; phases=[]; key=None
    for line in lines.splitlines():
        x=line.split()
        if x[0]=='PHASE':
            assert len(x)==4 and x[1] not in state
            assert int(x[3])==0,('stuck-button-before-phase',x)
            key=x[1]; phases.append(key);state[key]=([],[],[],int(x[2]),[])
        elif x[0] in ('RAW','LEGACY','RAW_CODE'):
            assert key is not None, line
            state[key][('RAW','LEGACY','RAW_CODE').index(x[0])].append(int(x[1]))
        elif x[0]=='DRAG':
            assert key is not None
            state[key][4].append(int(x[1]))
        elif x[0]=='FOCUS': focus.append(int(x[1]))
        else: global_events.append(tuple(x))
    assert ('REGISTER',str(48 if mode=='nolegacy' else 0)) in global_events
    assert ('READY',str(abi)) in global_events
    assert global_events[-3:]==[('REMOVE','1'),('DESTROY','1'),('EXIT','1')]
    assert not any(x[0]=='ERROR' for x in global_events)
    assert phases==['BASE','L','M','R','DRAG','RELEASED','DOUBLE','AWAY','BACK','RECOVER','TAIL']
    assert any(focus[i:i+3]==[1,0,1] for i in range(len(focus)-2))
    for k,b in [('BASE',None),('L',1),('M',2),('R',3),('DRAG',1),('RELEASED',None),('DOUBLE',1),('AWAY',None),('BACK',None),('RECOVER',1),('TAIL',None)]:
        ra,le,code,f,drag=state[k]
        assert f==(k!='AWAY'),(k,f)
        raw_expected=list(pairs[b][0] if b else ())
        legacy_expected=list(pairs[b][1] if b and mode=='default' else ())
        if k=='DOUBLE':
            raw_expected += [1,2]
            if mode=='default': legacy_expected += [515,514]
        assert ra==raw_expected,(k,'raw',ra)
        assert le==legacy_expected,(k,'legacy',le)
        assert bool(drag)==(k=='DRAG' and mode=='default'),(k,'held movement',drag)
        assert code==[0]*len(ra),(k,code)
    expected=[(b,d) for b in (1,2,3,1,1,1,1) for d in ('down','up')]
    # XI2 root observer: parse only RawButtonPress/Release blocks; never core events.
    actual=[]
    ev=None; source=None
    for l in xi.splitlines():
        if 'EVENT type' in l:
            source=None
            ev='down' if 'RawButtonPress' in l else 'up' if 'RawButtonRelease' in l else None
        elif ev and (m:=re.search(r'device:\s*\d+\s*\((\d+)\)',l)):
            source=int(m[1])
        elif ev and re.search(r'detail:\s*\d+',l):
            assert source==xtest_id,('XI2 source',source,xtest_id)
            actual.append((int(re.search(r'detail:\s*(\d+)',l)[1]),ev));ev=None
    assert actual==expected,('XI2',actual)
    # The pinned CaskPort patch set routes core ButtonPress/Release into
    # SEND_HWMSG_RAWINPUT; unlike the cited Valve source, its XI2 raw-button
    # generic event dispatch is absent. Do not conflate the Win32 WM_INPUT
    # functional contract with a specific XI2 implementation path.
    core=[(int(b)+1,"down" if d=="Press" else "up") for d,b in
          re.findall(r"X11DRV_Button(Press|Release) hwnd [^\s]+ button (\d+) pos",trace)]
    raw=[(int(b),d) for b,d in re.findall(r'X11DRV_RawButtonEvent.*?raw button \d+ \(raw: (\d+)\) (up|down)',trace)]
    unhandled=["down" if e.lower()=="f" else "up" for e in
               re.findall(r"X11DRV_GenericEvent Unhandled event 0x(f|10)\b",trace,re.I)]
    assert core==expected,('Wine core button handler',core)
    assert not raw,('unexpected XI2 raw dispatch in pinned CaskPort core route',raw)
    assert unhandled==[d for _,d in expected],('XI2 unhandled path witness',unhandled)
    return ("X11_FUNCTIONAL_PASS","CORE_PATH_EXACT","XI2_RAW_HANDLER_NOT_DISPATCHED")
if __name__=='__main__':
    _,a,b,c,abi,mode,source=sys.argv
    for label in verify(*(Path(p).read_text(errors='replace') for p in (a,b,c)),int(abi),mode,int(source)):
        print(label,abi,mode)
