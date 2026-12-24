#!/usr/bin/env python3
"""Synthetic mouse input on a private Xorg dummy server created by lane.sh."""
import os,re,sys,time,subprocess,signal,shutil,stat
from pathlib import Path
from oracle import verify
from sink_oracle import verify as verify_sink
from focus_gate import managed_focus,direct_wine_focus,hover_away,click_preflight
root,exe,work,abi,mode=sys.argv[1:]
background=mode in ("inputsink","bgdefault")
activation=os.environ.get("WINE68_ACTIVATION_PROBE")=="1"
assert not activation or background
root,exe,work=map(lambda p:Path(p).resolve(),(root,exe,work))
assert os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted"
work.mkdir(parents=True,exist_ok=False)
work_identity=work.stat().st_dev,work.stat().st_ino
assert work.stat().st_uid==os.getuid() and not root.is_relative_to(work)
assert os.statvfs(work).f_bavail*os.statvfs(work).f_frsize>=3*1024**3
env={k:os.environ[k] for k in ('DISPLAY','XAUTHORITY') if k in os.environ}
assert re.fullmatch(r':\d+',env['DISPLAY']) and Path(env['XAUTHORITY']).is_file()
(work/'home').mkdir()
env.update(PATH='/usr/bin:/bin',LC_ALL='C',HOME=str(work/'home'),
    WINEPREFIX=str(work/'pfx'),WINELOADER=str(root/'bin/wine'),WINESERVER=str(root/'bin/wineserver'),
    WINEDLLOVERRIDES='winemenubuilder.exe,mscoree,mshtml=d',WINEDEBUG='-all')
log=work/'app.log';cmd=work/'command.txt';cmd.write_text('')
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
def body():return log.read_text(errors='replace') if log.exists() else ''
probe_id=0
def phase(k,focused):
    global probe_id
    if background:
        # Establish both Win32 focus and true foreground before any stimulus.
        # Poll the actual observer, never synthesize a Windows activation.
        until=time.monotonic()+10;stable=0
        while time.monotonic()<until:
            probe_id+=1
            tmp=cmd.with_suffix('.new');tmp.write_text(f'PROBE {probe_id}\n');tmp.replace(cmd)
            match=waitfor(lambda:re.search(rf'(?m)^STATE {probe_id} ([01]) ([01]) ([0-7])$',body()),3)
            if tuple(map(int,match.groups()))==(focused,focused,0):
                stable+=1
                if stable==2:break
            else:stable=0
        if stable!=2:raise RuntimeError(f'Wine focus/foreground failed to stabilize at {k}')
    tmp=cmd.with_suffix('.new');tmp.write_text(k+'\n');tmp.replace(cmd)
    waitfor(lambda:re.search(rf'(?m)^PHASE {k} {focused} [0-7]$',body()))
    if background:
        waitfor(lambda:re.search(rf'(?m)^FOREGROUND {k} {focused}$',body()),3)
    time.sleep(.4)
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
def click(b):
    # No --window: xdotool uses XTEST server-level mouse events.
    run('xdotool','mousedown',str(b));time.sleep(.13)
    run('xdotool','mouseup',str(b));time.sleep(.5)
def stop(p):
    if p.poll() is None:
        os.killpg(p.pid,signal.SIGTERM)
        try:p.wait(timeout=5)
        except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
def server(*args,check=True):
    with (work/'cleanup.log').open('a') as f:
        r=subprocess.run([env['WINESERVER'],*args],env=env,stdout=f,stderr=subprocess.STDOUT,timeout=25,check=False)
        f.write(f'wineserver {args[0]} exit {r.returncode}\n');f.flush()
        if check:r.check_returncode()
        return r
try:
    info=run('xdpyinfo')
    assert 'XTEST' in info and 'XInputExtension' in info
    (work/'xdpyinfo.txt').write_text(info+'\n')
    devices=run('xinput','list','--long')
    (work/'xinput-list.txt').write_text(devices+'\n')
    ids=re.findall(r'Virtual core XTEST pointer\s+id=(\d+)',devices)
    assert len(ids)==1,('XTEST source device count',ids)
    xtest_id=int(ids[0])
    (work/'xtest-id.txt').write_text(str(xtest_id)+'\n')
    if background:
        native=exe.parent/'native-away'
        assert native.is_file() and os.access(native,os.X_OK)
        away=start([str(native)],'away.log',env)
        aw=locate('WINE68_INPUT_AWAY')
        # Verify native-to-native managed/EWMH switching before Wine.
        pre=start([str(native),'--window','WINE68_INPUT_PREFLIGHT'],'native-preflight.log',env)
        pw=locate('WINE68_INPUT_PREFLIGHT')
        a_rect=place(aw,650,100); p_rect=place(pw,40,80)
        nonoverlap(a_rect,p_rect)
        with (work/'native-preflight-witness.txt').open('w') as f:
            for name,w,rect in [('preflight',pw,p_rect),('away',aw,a_rect)]+([] if activation else [('preflight-return',pw,p_rect)]):
                focus(w)
                x,y,width,height=rect
                run('xdotool','mousemove','--sync',str(x+width//2),str(y+height//2))
                f.write(name+' '+native_query(w,rect)+'\n');f.flush()
            if activation:
                x,y,width,height=p_rect
                run('xdotool','mousemove','--sync',str(x+width//2),str(y+height//2))
                for i in range(2):
                    time.sleep(.3)
                    hit=run(str(native),'--hit',pw)
                    f.write(f'hover-{i} '+hit+'\n');f.flush()
                    hover_away(hit,pw,aw,(width//2,height//2))
                click(1)
                # Do not use a programmatic focus call: only the XTEST click
                # may activate the target. Two independent postclick witnesses.
                for i in range(2):
                    time.sleep(.3)
                    post=native_query(pw,p_rect)
                    f.write(f'clicked-{i} '+post+'\n');f.flush()
                click_preflight((work/'native-preflight.log').read_text(errors='replace'))
                f.write('NATIVE_CLICK_FOCUS_PREFLIGHT_PASS\n')
            f.write('NATIVE_MANAGED_PREFLIGHT_PASS\n')
        stop(pre)
    else:
        away=start(['xmessage','-title','WINE68_INPUT_AWAY','focus control'],'away.log',env)
    aw=locate('WINE68_INPUT_AWAY')
    # Independent established #68 bootstrap, no graphical first-start dialog.
    boot_env={k:v for k,v in env.items() if k not in ('DISPLAY','XAUTHORITY')}
    with (work/'bootstrap.log').open('w') as f:
        subprocess.run([env['WINELOADER'],'wineboot.exe','-u'],env=boot_env,stdout=f,stderr=subprocess.STDOUT,timeout=120,check=True)
    server('-k',check=False);server('-w')
    xi=start(['stdbuf','-oL','-eL','xinput','test-xi2','--root'],'xi2.log',env)
    time.sleep(.7);assert xi.poll() is None
    def winpath(p):return 'Z:'+str(p).replace('/','\\')
    app=start([env['WINELOADER'],str(exe),winpath(log),winpath(cmd),mode],'driver.log',{**env,'WINEDEBUG':'-all,+cursor,+loaddll,+event,+x11drv'})
    def ready():
        if app.poll() is not None:raise RuntimeError(f'Wine observer exit {app.returncode}')
        return f'READY {abi}\n' in body()
    waitfor(ready,60)
    w=locate('WINE68_INPUT_TARGET')
    if background:
        run('xdotool','windowmove','--sync',w,'40','80')
        w_rect=managed_geometry(w)
        a_rect=place(aw,650,100)
        nonoverlap(w_rect,a_rect)
    wine_focus(w)
    run('xdotool','mousemove','--window',w,'180','140')
    if background:
        phase('BASE',1)
        phase('FOREGROUND',1);click(1)
        # Managed native client moved outside Wine's measured rectangle.
        # Activation must update _NET_ACTIVE_WINDOW and actual X input focus;
        # native probe recursively hit-tests the root/frame/client chain.
        focus(aw)
        a_rect=managed_geometry(aw);w_rect=managed_geometry(w)
        nonoverlap(w_rect,a_rect)
        gx,gy,gw,gh=a_rect
        assert gw==300 and gh==300
        run('xdotool','mousemove','--sync',str(gx+gw//2),str(gy+gh//2))
        witness=work/'pointer-witness.log'
        def query(label):
            result=native_query(aw,a_rect)
            with witness.open('a') as f:f.write(label+' '+result+'\n')
        query('AWAY_READY')
        phase('AWAY',0)
        for b in (1,3):
            query(f'{b}-before-down')
            run('xdotool','mousedown',str(b))
            try:
                time.sleep(.2);query(f'{b}-after-down')
                query(f'{b}-before-up')
            finally:
                run('xdotool','mouseup',str(b))
            time.sleep(.5);query(f'{b}-after-up')
        query('AWAY_END')
        # Timer witness still sees Wine unfocused before we restore focus.
        phase('AWAY_END',0)
        if activation:
            # Actual click-to-focus, no direct focus API or simulated Win32 message.
            # The native client must still own X focus and EWMH activation before down.
            run('xdotool','mousemove','--window',w,'180','140')
            activation_log=work/'activation-witness.log'
            def hit(label):
                r=run(str(native),'--hit',w)
                assert re.fullmatch(r'NATIVE_HIT \d+ -?\d+ -?\d+ \d+ \d+ focus \d+ active \d+ root-child \d+',r),r
                with activation_log.open('a') as f:f.write(label+' '+r+'\n')
                return r.split()
            first_hit=run(str(native),'--hit',w)
            with (work/'focus-witness.log').open('a') as f:f.write('WINE_HOVER_BEFORE_PHASE '+first_hit+'\n')
            hover_away(first_hit,w,aw,(180,140))
            phase('ACTIVATE',0)
            pre=hit('before-down')
            assert int(pre[1])==int(w) and tuple(map(int,pre[4:6]))==(180,140)
            assert int(pre[7])==int(pre[9])==int(aw),pre
            run('xdotool','mousedown','1')
            try:
                time.sleep(.2);hit('after-down')
            finally:
                run('xdotool','mouseup','1')
            time.sleep(.5);hit('after-up')
            phase('ACTIVATE_END',1)
            desc=run(str(native),'--describe',w)
            assert desc.endswith(' within 1'),desc
            with activation_log.open('a') as f:f.write('after-focus '+desc+'\n')
        wine_focus(w)
        run('xdotool','mousemove','--window',w,'180','140')
        phase('BACK',1);click(1)
        phase('TAIL',1);time.sleep(2)
    else:
        phase('BASE',1)
        for name,b in [('L',1),('M',2),('R',3)]:
            phase(name,1);click(b)
        phase('DRAG',1)
        run('xdotool','mousedown','1')
        run('xdotool','mousemove','--window',w,'220','160')
        time.sleep(.2)
        run('xdotool','mouseup','1');time.sleep(.7)
        phase('RELEASED',1)
        # Motion after release MUST NOT carry stale MK_LBUTTON.
        run('xdotool','mousemove','--window',w,'240','165');time.sleep(.3)
        phase('DOUBLE',1)
        run('xdotool','click','--repeat','2','--delay','80','1')
        time.sleep(.7)
        focus(aw);phase('AWAY',0)
        focus(w);phase('BACK',1)
        phase('RECOVER',1);click(1)
        phase('TAIL',1);time.sleep(2)
    tmp=cmd.with_suffix('.new');tmp.write_text('EXIT\n');tmp.replace(cmd)
    rc=app.wait(timeout=45);(work/'exit.txt').write_text(str(rc)+'\n');assert rc==0
    waitfor(lambda:not subprocess.run(['xdotool','search','--onlyvisible','--name','^WINE68_INPUT_TARGET$'],capture_output=True,env=env,timeout=3).stdout.strip())
    # Terminate only this disposable Wine prefix's background services.
    server('-k',check=False);server('-w');stop(xi)
    trace=(work/'driver.log').read_text(errors='replace')
    assert 'winex11.drv' in trace.lower()
    if background:
        verify_sink(body(),(work/'xi2.log').read_text(errors='replace'),
                    (work/'away.log').read_text(errors='replace'),
                    (work/'pointer-witness.log').read_text(errors='replace'),int(abi),mode,xtest_id,
                    (work/'activation-witness.log').read_text(errors='replace') if activation else None, activation_reference=activation)
        labels=()
    else:
        labels=verify(body(),(work/'xi2.log').read_text(errors='replace'),trace,int(abi),mode,xtest_id)
finally:
    for p in reversed(proc):stop(p)
    prefix=work/'pfx'
    # Fail closed: remove only a freshly created, exact owned disposable
    # prefix after all tracked child processes ended and wineserver confirmed.
    if prefix.exists() or prefix.is_symlink():
        server('-k',check=False)
        server('-w')
        st=prefix.lstat()
        assert (work.stat().st_dev,work.stat().st_ino)==work_identity
        assert prefix.resolve()==prefix and stat.S_ISDIR(st.st_mode)
        assert st.st_dev==work.stat().st_dev and st.st_uid==os.getuid()
        assert shutil.rmtree.avoids_symlink_attacks
        shutil.rmtree(prefix)
        assert not prefix.exists() and not prefix.is_symlink()
        with (work/'cleanup.log').open('a') as f:f.write('FRESH_PREFIX_REMOVED_AFTER_WAIT\n')
for label in labels:
    print(label,abi,mode)
