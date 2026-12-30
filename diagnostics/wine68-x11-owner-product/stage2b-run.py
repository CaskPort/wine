#!/usr/bin/env python3
"""Synthetic mouse input on a private Xorg dummy server created by lane.sh."""
import os,re,sys,time,subprocess,signal,shutil,stat,json
from pathlib import Path
import importlib.util
from focus_gate import managed_focus,direct_wine_focus
from motion_wire import DELTAS
from stage2b_motion import verify_stage2b_motion
from stage2b_owner import parse as parse_owner, ready as owner_ready, verify_stage2b

# The fixture is intentionally named fanout-oracle.py on disk, not an
# importable Python identifier. Load that exact sibling and no fallback.
oracle_path=Path(__file__).resolve().with_name('fanout-oracle.py')
oracle_spec=importlib.util.spec_from_file_location('fanout_oracle',oracle_path)
if oracle_spec is None or oracle_spec.loader is None:
    raise ImportError(f'Cannot load exact fanout oracle: {oracle_path}')
oracle=importlib.util.module_from_spec(oracle_spec)
oracle_spec.loader.exec_module(oracle)
motion_path=Path(__file__).resolve().with_name('motion-oracle.py')
motion_spec=importlib.util.spec_from_file_location('motion_oracle',motion_path)
if motion_spec is None or motion_spec.loader is None:
    raise ImportError(f'Cannot load exact motion oracle: {motion_path}')
motion_oracle=importlib.util.module_from_spec(motion_spec)
motion_spec.loader.exec_module(motion_oracle)
verify=motion_oracle.verify

if sys.argv[1:]==['--import-check']:
    assert callable(verify_stage2b) and callable(verify_stage2b_motion) and callable(verify) and callable(oracle.parse_host) and callable(oracle.classify_host)
    assert callable(managed_focus) and callable(direct_wine_focus)
    print('STAGE2B_ENTRYPOINT_IMPORT_PASS')
    raise SystemExit(0)
root,exe,work,abi,mode=sys.argv[1:]
assert mode=="stage2b"
background=True
root,exe,work=map(lambda p:Path(p).resolve(),(root,exe,work))
scope_keys=('RUNNER_ENVIRONMENT','RUNNER_TEMP','GITHUB_REPOSITORY','GITHUB_REPOSITORY_ID',
            'GITHUB_REF_NAME','GITHUB_EVENT_NAME','GITHUB_RUN_ATTEMPT')
scope={k:os.environ[k] for k in scope_keys}
assert scope['RUNNER_ENVIRONMENT']=='github-hosted' and scope['GITHUB_REPOSITORY']=='CaskPort/wine'
assert scope['GITHUB_REPOSITORY_ID']=='1389904798' and scope['GITHUB_REF_NAME']=='dot/diag-wine68-x11-owner-product-replay'
assert scope['GITHUB_EVENT_NAME']=='push' and scope['GITHUB_RUN_ATTEMPT']=='1'
assert root==Path(scope['RUNNER_TEMP'])/'install68'
assert work==Path(scope['RUNNER_TEMP'])/f'xorg-{abi}-fanout'/'probe'
work.mkdir(parents=True,exist_ok=False)
work_identity=work.stat().st_dev,work.stat().st_ino
assert work.stat().st_uid==os.getuid() and not root.is_relative_to(work)
assert os.statvfs(work).f_bavail*os.statvfs(work).f_frsize>=3*1024**3
env={k:os.environ[k] for k in ('DISPLAY','XAUTHORITY') if k in os.environ}
assert re.fullmatch(r':\d+',env['DISPLAY']) and Path(env['XAUTHORITY']).is_file()
(work/'home').mkdir()
env.update(scope)
env.update(PATH='/usr/bin:/bin',LC_ALL='C',HOME=str(work/'home'),
    WINEPREFIX=str(work/'pfx'),WINELOADER=str(root/'bin/wine'),WINESERVER=str(root/'bin/wineserver'),
    WINEDLLOVERRIDES='winemenubuilder.exe,mscoree,mshtml=d',WINEDEBUG='-all')
proc=[]
def start(a,name,runenv=None):
    f=(work/name).open('w')
    p=subprocess.Popen(a,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,env=runenv)
    f.close();proc.append(p);return p
def run(*a):
    return subprocess.check_output(a,text=True,timeout=12,env={**env,'WINEDEBUG':'-all'}).strip()
def waitfor(pred,seconds=30):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        value=pred()
        if value:return value
        time.sleep(.1)
    raise RuntimeError('timeout waiting for witness')
def body(name):
    path=work/(name+'.log')
    return path.read_text(errors='replace') if path.exists() else ''
probe_id=0
actors=('sink','default','receiver')
def send(name,line):
    cmd=work/(name+'.command')
    tmp=cmd.with_suffix('.new');tmp.write_text(line+'\n');tmp.replace(cmd)
def phase(label,focused,expected_host=None):
    global probe_id
    selected=expected_host
    assert (focused=='receiver')==label.startswith('WINE')
    for name in actors:
        expected=int(name==focused)
        stable=0; previous=None; deadline=time.monotonic()+12;reason='no observation'
        while time.monotonic()<deadline and stable<2:
            probe_id+=1
            send(name,f'PROBE {probe_id}')
            m=waitfor(lambda:re.search(rf'(?m)^STATE {probe_id} ([01]) ([01]) ([0-7]) (\d+)$',body(name)),5)
            h=waitfor(lambda:re.search(rf'(?m)^HOST {probe_id} [^\r\n]+$',body(name)),5)
            observed=tuple(map(int,m.groups()))
            try:
                metadata=oracle.parse_host(h[0].split())
                category=oracle.classify_host(observed,metadata,label,name,hwnds,pids)
                candidate=(category,metadata)
                valid=selected is None or selected==candidate
                reason='host disagreement' if not valid else 'valid'
            except (AssertionError,ValueError) as e:
                candidate=None;valid=False;reason=str(e)
            current=(observed,candidate)
            stable=stable+1 if valid and current==previous else int(valid)
            previous=current
        assert stable==2,(name,label,m.groups(),h[0],reason)
        if selected is None:selected=previous[1]
        with (work/'host-witness.log').open('a') as f:
            f.write(f'{label} {name} {selected[0]} probe {probe_id} {selected[1]}\n')
        send(name,label)
        waitfor(lambda:re.search(rf'(?m)^PHASE {label} {previous[0][0]} 0$',body(name)),3)
        waitfor(lambda:re.search(rf'(?m)^FOREGROUND {label} {expected}$',body(name)),3)
    print('HOST_PHASE_WITNESSED',abi,label,selected[0],selected[1],flush=True)
    time.sleep(.3)
    return selected
def locate(title):
    def query():
        r=subprocess.run(['xdotool','search','--onlyvisible','--name','^'+title+'$'],text=True,capture_output=True,timeout=3,env=env)
        ids=r.stdout.split()
        if len(ids)>1:raise RuntimeError(f'ambiguous window {title}: {ids}')
        return ids[0] if len(ids)==1 else None
    return waitfor(query)
def focus(w):
    if background:
        # EWMH WM-managed activation is necessary for Wine's foreground
        # state, unlike XSetInputFocus on an override-redirect window.
        def invoke(*args):
            return subprocess.run(['xdotool',*args],text=True,capture_output=True,
                                  timeout=3,env={**env,'WINEDEBUG':'-all'})
        with (work/'focus-witness.log').open('a') as f:
            def record(line):
                f.write(line+'\n');f.flush()
            managed_focus(w,invoke,record)
    else:
        run('xdotool','windowfocus','--sync',w)
        waitfor(lambda:run('xdotool','getwindowfocus')==w)

def wine_focus(w):
    if not background:
        focus(w);return
    def invoke(*args):
        return subprocess.run(['xdotool',*args],text=True,capture_output=True,timeout=10,
                              env={**env,'WINEDEBUG':'-all'})
    with (work/'focus-witness.log').open('a') as f:
        def record(line):
            f.write(line+'\n');f.flush()
        direct_wine_focus(w,invoke,lambda:run(str(native),'--describe',w),record)

def managed_geometry(w):
    match=re.fullmatch(r'NATIVE_GEOMETRY (-?\d+) (-?\d+) (\d+) (\d+)',run(str(native),'--geometry',w))
    assert match
    return tuple(map(int,match.groups()))

def place(w,x,y):
    run('xdotool','windowmove','--sync',w,str(x),str(y))
    run('xdotool','windowsize','--sync',w,'300','300')
    return managed_geometry(w)

def nonoverlap(a,b):
    ax,ay,aw,ah=a;bx,by,bw,bh=b
    width,height=map(int,run('xdotool','getdisplaygeometry').split())
    assert all(x>=0 and y>=0 and w>0 and h>0 and x+w<=width and y+h<=height for x,y,w,h in (a,b)),(a,b,width,height)
    assert ax+aw<=bx or bx+bw<=ax or ay+ah<=by or by+bh<=ay,(a,b)

def native_query(w,rect):
    gx,gy,gw,gh=rect
    result=run(str(native),'--query',w)
    match=re.fullmatch(r'NATIVE_QUERY_OK (\d+) (-?\d+) (-?\d+) (\d+) (\d+) focus (\d+) active (\d+) root-child (\d+)',result)
    assert match and all(int(match[i])==int(w) for i in (1,6,7)) and int(match[8])>0
    assert (int(match[2]),int(match[3]))==(gx+gw//2,gy+gh//2)
    assert (int(match[4]),int(match[5]))==(gw//2,gh//2)
    return result
def stop(p):
    if p.poll() is None:
        os.killpg(p.pid,signal.SIGTERM)
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
marker=work/'unknown-server-state'
quiesce_attempted=False
quiesce_ok=False
def begin_server_scope():
    global quiesce_attempted,quiesce_ok
    assert not marker.exists() and not marker.is_symlink()
    with marker.open('x') as f:f.write('PRIVATE_XORG_WINE_SERVER_SCOPE\n')
    quiesce_attempted=False;quiesce_ok=False
def quiesce_once(log):
    global quiesce_attempted,quiesce_ok
    assert not quiesce_attempted and marker.is_file() and not marker.is_symlink()
    quiesce_attempted=True
    helper=Path(__file__).resolve().with_name('stage2b-quiesce.py')
    subprocess.run([sys.executable,'-B',str(helper),str(root),str(work),str(work/'pfx'),str(work/log)],
                   env=env,timeout=90,check=True)
    assert not marker.exists() and not marker.is_symlink()
    records=[json.loads(line.removeprefix('QUIESCE ')) for line in (work/log).read_text().splitlines()
             if line.startswith('QUIESCE ')]
    verdict=[row for row in records if row.get('event')=='verdict'][-1]
    assert verdict.get('status')=='QUIESCED' and verdict.get('observations',0)>=2
    quiesce_ok=True
    return verdict['identity']
try:
    info=run('xdpyinfo')
    assert 'XTEST' in info and 'XInputExtension' in info
    (work/'xdpyinfo.txt').write_text(info+'\n')
    devices=run('xinput','list','--long')
    (work/'xinput-list.txt').write_text(devices+'\n')
    ids=re.findall(r'Virtual core XTEST pointer\s+id=(\d+)',devices)
    assert len(ids)==1
    xtest_id=int(ids[0]);(work/'xtest-id.txt').write_text(str(xtest_id)+'\n')
    native=exe.parent/'native-away'
    assert native.is_file() and os.access(native,os.X_OK)
    away=start([str(native)],'away.log',env);aw=locate('WINE68_INPUT_AWAY')
    # Preserve native managed focus setup, no click during bootstrap.
    pre=start([str(native),'--window','WINE68_INPUT_PREFLIGHT'],'native-preflight.log',env)
    pw=locate('WINE68_INPUT_PREFLIGHT')
    a_rect=place(aw,650,100);p_rect=place(pw,40,80)
    nonoverlap(a_rect,p_rect)
    with (work/'native-preflight-witness.txt').open('w') as f:
        for name,w,rect in [('preflight',pw,p_rect),('away',aw,a_rect),('preflight-return',pw,p_rect)]:
            focus(w);x,y,width,height=rect
            run('xdotool','mousemove','--sync',str(x+width//2),str(y+height//2))
            f.write(name+' '+native_query(w,rect)+'\n');f.flush()
        f.write('NATIVE_MANAGED_PREFLIGHT_PASS\n')
    stop(pre)
    boot_env={k:v for k,v in env.items() if k not in ('DISPLAY','XAUTHORITY')}
    begin_server_scope()
    with (work/'bootstrap.log').open('w') as f:
        subprocess.run([env['WINELOADER'],'wineboot.exe','-u'],env=boot_env,stdout=f,stderr=subprocess.STDOUT,timeout=120,check=True)
    quiesce_once('bootstrap-cleanup.log')
    begin_server_scope()
    def winpath(p):return 'Z:'+str(p).replace('/','\\')
    apps={};xwins={};hwnds={};pids={}
    for name,registration,pos in [('sink','inputsink',(40,430)),('default','bgdefault',(360,430)),('receiver','bgdefault',(40,80))]:
        title='WINE68_FANOUT_'+name.upper()
        (work/(name+'.command')).write_text('')
        app=start([env['WINELOADER'],str(exe),winpath(work/(name+'.log')),winpath(work/(name+'.command')),registration,title],name+'-driver.log',{**env,'WINEDEBUG':'-all,+cursor,+loaddll,+event,+x11drv,+win,+server'})
        apps[name]=app
        waitfor(lambda:f'READY {abi}\n' in body(name) and app.poll() is None,60)
        m=re.search(r'(?m)^HWND (\d+)$',body(name));assert m
        hwnds[name]=int(m[1]);assert hwnds[name]
        m=re.search(r'(?m)^PID (\d+)$',body(name));assert m
        pids[name]=int(m[1])
        xwins[name]=locate(title)
        place(xwins[name],*pos)
    assert len(set(hwnds.values()))==len(set(xwins.values()))==len(set(pids.values()))==3
    # The receiver's actual geometry and external native area must be distinct.
    receiver_rect=managed_geometry(xwins['receiver']);a_rect=managed_geometry(aw)
    nonoverlap(receiver_rect,a_rect)
    for name in ('sink','default'):
        nonoverlap(managed_geometry(xwins[name]),receiver_rect)
        nonoverlap(managed_geometry(xwins[name]),a_rect)
    helper=exe.parent/'relative-motion'
    assert helper.is_file() and os.access(helper,os.X_OK)
    def query(label,w,rect):
        result=run(str(native),'--query',w)
        m=re.fullmatch(r'NATIVE_QUERY_OK (\d+) (-?\d+) (-?\d+) (\d+) (\d+) focus (\d+) active (\d+) root-child (\d+)',result)
        assert m and all(int(m[i])==int(w) for i in (1,6,7)) and int(m[8])>0
        gx,gy,gw,gh=rect;rx,ry,wx,wy=map(int,m.groups()[1:5])
        assert (rx,ry)==(gx+wx,gy+wy) and 0<=wx<gw and 0<=wy<gh
        with (work/'pointer-witness.log').open('a') as f:f.write(label+' '+result+'\n')
        return rx,ry
    # Preserve historical four-vector oracle; this separate trace uses one unique event per phase.
    states={};receiver_tid=None
    def read_owner():
        # The server is started by the sink. Its actual protocol trace is on this stream.
        return parse_owner((work/'sink-driver.log').read_text(errors='replace'),partial=True)
    def native_phase(label,w,rect,owner):
        global receiver_tid
        try:first=len(read_owner())
        except AssertionError as e:
            print('STAGE2B_LIFECYCLE_ERROR',label,str(e),flush=True);first=0
        if owner:wine_focus(w)
        else:focus(w)
        x,y,width,height=rect
        run('xdotool','mousemove','--sync',str(x+width//2),str(y+height//2))
        assert query(label+'-center',w,rect)==(x+width//2,y+height//2)
        host=phase(label,owner)
        tid=host[1][4]
        if owner:receiver_tid=tid
        try:
            state=waitfor(lambda:owner_ready(read_owner(),first,label,tid,receiver_tid),6)
        except (AssertionError,RuntimeError,KeyError,ValueError) as e:
            state=None
            print('STAGE2B_OWNER_NOT_READY',abi,label,str(e),flush=True)
        states[label]=state
        lifecycle=''.join(line for line in (work/'sink-driver.log').read_text(errors='replace').splitlines(keepends=True)
                         if line.endswith('\n') and re.match(r'^[0-9a-f]+: x11_raw_motion_',line))
        assert len(lifecycle.encode())<1024*1024, ('owner lifecycle trace too large',label)
        (work/(label+'-owner-lifecycle.log')).write_text(lifecycle)
        with (work/'stage2b-owner-state.log').open('a') as f:
            f.write(json.dumps({'phase':label,'state':state,'trace_rows_before':first})+'\n')
        monlog=work/(label+'-motion.log')
        monitor=start([str(helper),'monitor'],monlog.name,env)
        waitfor(lambda:re.search(r'(?m)^XI2_RAW_MOTION_READY 2 [1-9]\d*$',monlog.read_text(errors='replace')) if monlog.exists() else None,5)
        offsets={n:(work/(n+'-driver.log')).stat().st_size for n in actors}
        for i,(dx,dy) in enumerate((DELTAS[label],)):
            before=query(label+f'-{i}-before',w,rect)
            sent=run(str(helper),'move',str(dx),str(dy))
            after=query(label+f'-{i}-after',w,rect)
            m=re.fullmatch(r'XTEST_RELATIVE_SENT (-?\d+) (-?\d+) (-?\d+) (-?\d+) (-?\d+) (-?\d+)',sent)
            assert m and tuple(map(int,m.groups()))==(dx,dy,*before,*after),(label,i,sent,before,after)
            assert (after[0]-before[0])*dx>0 and (after[1]-before[1])*dy>0,(label,i,before,after)
            with (work/'native-motion-send.log').open('a') as f:f.write(label+' '+sent+'\n')
            waitfor(lambda:len(re.findall(r'(?m)^RAW_MOTION ',monlog.read_text(errors='replace')))>=i+1,5)
            time.sleep(1.0)
        # Capture byte-exact bounded phase slices before future focus/motion.
        for n in actors:
            with (work/(n+'-driver.log')).open('rb') as src:
                src.seek(offsets[n]); chunk=src.read()
            assert len(chunk)<16*1024*1024, ('wire phase log too large',label,n,len(chunk))
            (work/(label+'-'+n+'-wire.log')).write_bytes(chunk)
        stop(monitor)
        phase(label+'_END',owner,host)
    native_phase('WINE_A',xwins['receiver'],receiver_rect,'receiver')
    native_phase('NATIVE',aw,a_rect,None)
    native_phase('WINE_B',xwins['receiver'],receiver_rect,'receiver')
    for name in actors:send(name,'EXIT')
    for name,app in apps.items():assert app.wait(timeout=30)==0
    traces='\n'.join((work/(name+'-driver.log')).read_text(errors='replace') for name in actors)
    assert 'winex11.drv' in traces.lower()
    slices={k:{n:(work/(k+'-'+n+'-wire.log')).read_text(errors='replace') for n in actors} for k in DELTAS}
    errors=[]
    # Both independent oracles run even if one fails. Do not report wire admission as observed WM_INPUT.
    try:
        verify_stage2b(slices,states,int(abi))
    except (AssertionError,KeyError,ValueError,TypeError) as e:
        print('STAGE2B_OWNER_WIRE_FAIL',abi,str(e),flush=True)
        errors.append(str(e))
    try:
        verify_stage2b_motion({name:body(name) for name in actors},
           slices,
           {k:(work/(k+'-motion.log')).read_text(errors='replace') for k in DELTAS},
           (work/'native-motion-send.log').read_text(errors='replace'),
           xtest_id,int(abi),oracle,motion_oracle)
    except (AssertionError,KeyError,ValueError,TypeError) as e:
        print('STAGE2B_MOTION_FAIL',abi,str(e),flush=True)
        errors.append(str(e))
    if errors:raise AssertionError(('STAGE2B_ACTUAL_NOT_PROVEN',errors))
    print('STAGE2B_NATIVE_RELATIVE_MOTION_PASS',abi,flush=True)
finally:
    # Stop only child groups we created; never search/kill unrelated processes.
    for p in reversed(proc):stop(p)
    prefix=work/'pfx';final_identity=None
    if quiesce_attempted and not quiesce_ok:raise RuntimeError('PRIVATE_SERVER_UNKNOWN: prior quiescence failure')
    if marker.exists() or marker.is_symlink():
        # A failed prior independent check is UNKNOWN, not permission to retry.
        if quiesce_attempted:raise RuntimeError('PRIVATE_SERVER_UNKNOWN: prior quiescence failure')
        final_identity=quiesce_once('cleanup.log')
    elif prefix.exists() or prefix.is_symlink():
        # Bootstrap quiesced before a later setup exception: independently
        # establish final cleanup, rather than relying on the stale observation.
        begin_server_scope();final_identity=quiesce_once('cleanup.log')
    assert not marker.exists() and not marker.is_symlink()
    if prefix.exists() or prefix.is_symlink():
        st=prefix.lstat()
        assert final_identity==[st.st_dev,st.st_ino], 'prefix identity changed after quiescence'
        assert (work.stat().st_dev,work.stat().st_ino)==work_identity
        assert prefix.resolve()==prefix and stat.S_ISDIR(st.st_mode)
        assert st.st_dev==work.stat().st_dev and st.st_uid==os.getuid()
        assert shutil.rmtree.avoids_symlink_attacks
        shutil.rmtree(prefix)
        assert not prefix.exists() and not prefix.is_symlink()
        with (work/'cleanup.log').open('a') as f:f.write('FRESH_PREFIX_REMOVED_AFTER_WAIT\n')
