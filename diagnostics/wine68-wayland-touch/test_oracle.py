from oracle import STEPS,DISTINCT,verify
def fixture(badid=False):
    module='CASK_TOUCH_SEAT_READY\nCASK_TOUCH_TARGET_MAPPED CASKPORT_TOUCH_TARGET\n'
    wire='winewayland.drv\n';driver='';app=['SCREEN 0 0 800 600','READY 64']
    active={};n=0
    for k,(kind,s,x,y) in enumerate(STEPS):
        if kind=='DOWN':active[s]=s if badid else s+2
        pid=active[s]
        if kind=='UP':del active[s]
        module+=f'CASK_TOUCH_STEP {k} {kind} {s} {x} {y} focus-resources={"present" if active else "empty"} contacts={len(active)}\n'
        args=f'12, 34, wl_surface@12, {s}, {x}.0, {y}.0' if kind=='DOWN' else f'34, {s}, {x}.0, {y}.0' if kind=='MOTION' else f'12, 34, {s}'
        wire+=f'wl_touch@20.{kind.lower()}({args})\nwl_touch@20.frame()\n'
        if k and STEPS[k]==STEPS[k-1]:continue
        driver+=f'touch_handle_{kind.lower()} hwnd=0x123 '+(f'id={s} ' if kind!='MOTION' else '')+(f'pos=({x}.0,{y}.0)' if kind!='UP' else '')+'\n'
        msg={'DOWN':582,'MOTION':581,'UP':583}[kind];n+=1
        t,typ=(0,1) if badid and s==0 else (1,4) if badid and s==1 else (1,2)
        flag={'DOWN':65536,'MOTION':131072,'UP':262144}[kind]
        app.append(f'PTR {n} {msg} {pid} {x} {y} {t} {typ} 1 2 {pid} {x} {y} {flag} 0 0 800 600')
    module+='CASK_TOUCH_FIXTURE_DONE\n';app.extend(['DESTROY 1',f'EXIT {n} 4 1 0'])
    return module,wire+driver,'\n'.join(app)
m,t,a=fixture();assert verify(m,t,a,64)
m,t,a=fixture(True);assert not verify(m,t,a,64),'slot0/1 API errors must remain separate from motion pass'
m,t,a=fixture()
bad=[(m.replace('focus-resources=present contacts=1','focus-resources=empty contacts=1',1),t,a),
     (m,t.replace('wl_touch@20.motion(34, 7, 320.0, 220.0)\nwl_touch@20.frame()\n','',1),a),
     (m,t.replace('touch_handle_motion hwnd=0x123 pos=(320.0,220.0)\n','',1),a),
     (m,t+'touch_handle_motion hwnd=0x123 pos=(320.0,220.0)\n',a),
     (m,t,a.replace('PTR 2 581 9 320 220','PTR 2 581 9 180 150',1)),
     (m,t,a.replace('PTR 1 582 9 180 150 1 2','PTR 1 582 9 180 150 1 4',1)),
     (m,t,a.replace('SCREEN 0 0 800 600','SCREEN 0 0 1024 768')),
     (m,t,a.replace('DESTROY 1','DESTROY 0')),
     (m,t,a.replace('PTR 6 582 3','PTR 6 582 2')),
     (m,t+'Loaded winex11.drv\n',a)]
for mm,tt,aa in bad:
    try:r=verify(mm,tt,aa,64)
    except AssertionError:pass
    else:assert not r
print('TOUCH_ORACLE_PASS 1 normal +1 ID-specific red +10 negative controls (synthetic)')
