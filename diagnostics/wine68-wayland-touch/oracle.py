"""Independent compositor, Wayland wire, driver and PE pointer witnesses."""
import re
STEPS=[('DOWN',7,180,150),('MOTION',7,320,220),('MOTION',7,320,220),
       ('MOTION',7,460,300),('UP',7,460,300),('DOWN',0,210,160),
       ('DOWN',1,400,200),('MOTION',0,290,220),('MOTION',1,480,280),
       ('UP',0,290,220),('MOTION',1,500,320),('UP',1,500,320),
       ('DOWN',0,240,350),('MOTION',0,340,420),('UP',0,340,420)]
DISTINCT=[v for i,v in enumerate(STEPS) if not (i and v==STEPS[i-1])]
DOWN=0x246;UPDATE=0x245;UP=0x247;ENTER=0x249;LEAVE=0x24a
PT_TOUCH=2
def near(a,b):return all(abs(x-y)<=1 for x,y in zip(a,b))
def module_verify(log):
    assert log.count('CASK_TOUCH_SEAT_READY')==1 and log.count('CASK_TOUCH_TARGET_MAPPED CASKPORT_TOUCH_TARGET')==1
    assert log.count('CASK_TOUCH_FIXTURE_DONE')==1 and 'CASK_TOUCH_FAIL' not in log
    rows=re.findall(r'CASK_TOUCH_STEP (\d+) (DOWN|MOTION|UP) (-?\d+) (\d+) (\d+) focus-resources=(present|empty) contacts=(\d+)',log)
    assert len(rows)==len(STEPS)
    held=set()
    for idx,(row,expected) in enumerate(zip(rows,STEPS)):
        k,kind,slot,x,y,focus,count=row;slot=int(slot)
        assert int(k)==idx and (kind,slot,int(x),int(y))==expected
        if kind=='DOWN':assert slot not in held;held.add(slot)
        if kind=='UP':assert slot in held;held.remove(slot)
        assert int(count)==len(held)
        assert (focus=='present')==bool(held),row
    assert not held
def wire_verify(trace):
    # libwayland client debug: received events only; an app cannot forge this
    # with SendInput or PostMessage.
    objects=set();surfaces=set();actions=[];frames=0;last=None
    pat=re.compile(r'wl_touch[@#](\d+)\.(down|motion|up|frame|cancel)\(([^\n]*)\)')
    for m in pat.finditer(trace):
        obj,event,args=m.groups();objects.add(obj)
        assert event!='cancel'
        a=[x.strip() for x in args.split(',')]
        if event=='frame':
            assert last is not None;frames+=1;last=None;continue
        assert last is None,'missing frame before next edge'
        if event=='down':
            assert len(a)==6 and re.fullmatch(r'wl_surface[@#]\d+',a[2]),a
            surfaces.add(a[2]);slot=int(a[3]);last=('DOWN',slot,float(a[4]),float(a[5]))
        elif event=='motion':
            assert len(a)==4,a
            last=('MOTION',int(a[1]),float(a[2]),float(a[3]))
        else:
            assert len(a)==3,a
            last=('UP',int(a[2]),None,None)
        actions.append(last)
    assert len(objects)==len(surfaces)==1 and last is None and frames==len(STEPS),(objects,surfaces,frames)
    assert len(actions)==len(STEPS)
    for actual,expected in zip(actions,STEPS):
        assert actual[:2]==expected[:2],(actual,expected)
        if actual[0]!='UP':assert near(actual[2:],expected[2:]),(actual,expected)
def driver_verify(trace):
    assert 'winewayland.drv' in trace.lower(),'Wine Wayland driver not witnessed'
    assert not re.search(r'Loaded .*winex11\.drv',trace,re.I),'X11 fallback'
    down=re.findall(r'touch_handle_down hwnd=[^\s]+ id=(-?\d+) pos=\((-?[\d.]+),(-?[\d.]+)\)',trace)
    motion=re.findall(r'touch_handle_motion hwnd=[^\s]+ pos=\((-?[\d.]+),(-?[\d.]+)\)',trace)
    up=re.findall(r'touch_handle_up hwnd=[^\s]+ id=(-?\d+)',trace)
    expected_down=[s for s in DISTINCT if s[0]=='DOWN']
    expected_move=[s for s in DISTINCT if s[0]=='MOTION']
    assert len(down)==len(expected_down) and [int(x[0]) for x in down]==[s[1] for s in expected_down],down
    assert all(near(tuple(map(float,x[1:])),s[2:]) for x,s in zip(down,expected_down))
    assert len(motion)==len(expected_move),('duplicate/missing driver motion',motion)
    assert all(near(tuple(map(float,x)),s[2:]) for x,s in zip(motion,expected_move))
    assert list(map(int,up))==[s[1] for s in DISTINCT if s[0]=='UP'],up
    assert 'Invalid or stale id=' not in trace
def app_verify(log,abi,slot7_only=False):
    lines=log.splitlines()
    assert lines.count(f'READY {abi}')==1 and lines.count('SCREEN 0 0 800 600')==1
    if not slot7_only: assert lines.count('DESTROY 1')==1
    exits=[l for l in lines if l.startswith('EXIT ')]
    if not slot7_only: assert len(exits)==1 and exits[0].split()[2:]==['4','1','0'],exits
    ptr=[l.split() for l in lines if l.startswith('PTR ')]
    assert 0<len(ptr)<=3000
    if not slot7_only: assert int(exits[0].split()[1])==len(ptr)
    ids={};held={};next_event=0;bad=[];slot7_complete=False
    for n,row in enumerate(ptr,1):
        assert len(row)==18,row
        seq,msg,pid,x,y,t,typ,info,it,ip,ix,iy,flags,l,top,r,b=map(int,row[1:])
        assert seq==n and (l,top,r,b)==(0,0,800,600),row
        if msg in (ENTER,LEAVE):continue
        assert msg in (DOWN,UPDATE,UP)
        if msg==DOWN:
            assert next_event<len(DISTINCT)
            want= DISTINCT[next_event]
            assert want[0]=='DOWN' and near((x,y),want[2:]) and pid not in ids,('down',row,want)
            slot=want[1];assert slot not in held
            ids[pid]=slot;held[slot]=(x,y);next_event+=1
        else:
            assert pid in ids,('event for inactive pointer',row)
            slot=ids[pid]
            if msg==UPDATE and near((x,y),held[slot]):
                # wineserver intentionally requeues stationary updates every 16ms.
                pass
            else:
                assert next_event<len(DISTINCT)
                want=DISTINCT[next_event]
                assert want[:2]==(('MOTION' if msg==UPDATE else 'UP'),slot) and near((x,y),want[2:]),('changed event',row,want)
                held[slot]=(x,y);next_event+=1
        want_flag={DOWN:0x10000,UPDATE:0x20000,UP:0x40000}[msg]
        api_ok=(pid>=2 and t==1 and typ==PT_TOUCH and info==1 and it==PT_TOUCH and ip==pid and (ix,iy)==(x,y) and flags&want_flag)
        if not api_ok:
            bad.append((slot,pid,msg,t,typ,info,it,ip,ix,iy,flags))
            if slot==7:raise AssertionError(('slot7 pointer API',bad[-1]))
        if msg==UP:
            if slot==7:
                assert next_event==4
                slot7_complete=True
                if slot7_only: return True
            del ids[pid];del held[slot]
    if slot7_only: return False
    assert next_event==len(DISTINCT) and not held and not ids and slot7_complete,(next_event,held)
    print('TOUCH_MULTI_CONTACT_MOVEMENT_REUSE_PASS',abi,flush=True)
    if bad:
        # Record one bounded representative per contact/API outcome, not repeated timer spam.
        unique=list(dict.fromkeys((s,p,m,t,ty,i,it) for s,p,m,t,ty,i,it,*_ in bad))
        print('TOUCH_CONTACT_ID_API_FAIL',abi,unique,flush=True)
        return False
    print('TOUCH_CONTACT_ID_API_PASS',abi,flush=True)
    return True
def verify(module,trace,app,abi):
    module_verify(module);wire_verify(trace)
    print('COMPOSITOR_WL_TOUCH_EXACT_PASS',abi,flush=True)
    driver_verify(trace)
    print('TOUCH_DRIVER_CHANGED_ONLY_PASS',abi,flush=True)
    assert app_verify(app,abi,slot7_only=True),'slot7 incomplete'
    print('TOUCH_SLOT7_MOVEMENT_PASS',abi,flush=True)
    return app_verify(app,abi)
