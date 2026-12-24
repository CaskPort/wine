"""One already-sealed Wine archive, one private Weston lane."""
import os,signal,subprocess as sp,sys,time
from pathlib import Path
from oracle import verify
root,fixtures,abi,work,out=map(str,sys.argv[1:])
root,fixtures,work,out=map(Path,(root,fixtures,work,out));abi=int(abi)
assert os.environ.get('GITHUB_ACTIONS')=='true' and os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
wine=root/'bin/wine';exe=fixtures/f'observer-{abi}.exe'
env={**os.environ,'WAYLAND_DEBUG':'client','WINEDEBUG':'-all,+cursor,+waylanddrv,+loaddll'}
assert 'DISPLAY' not in env and 'WAYLAND_SOCKET' not in env
assert env['WAYLAND_DISPLAY']=='cask-touch'
app=out/'observer.log';driver=out/'driver.log'
module=out/'weston.log'
limit=32*1024*1024
def read(p):return p.read_text(errors='replace') if p.exists() else ''
with app.open('w') as a,driver.open('w') as b:
    p=sp.Popen([str(wine),str(exe)],env=env,stdout=a,stderr=b,start_new_session=True)
    runtime_issue=None
    try:
        deadline=time.monotonic()+60
        while f'READY {abi}' not in read(app).splitlines():
            assert p.poll() is None,'observer exited before READY'
            assert 'CASK_TOUCH_FAIL' not in read(module),'compositor fixture failed before READY'
            assert time.monotonic()<deadline,'observer READY timeout'
            assert sum(q.stat().st_size for q in (app,driver,module))<limit,'trace bound'
            time.sleep(.1)
        rt=Path(env['XDG_RUNTIME_DIR'])
        temp=rt/'touch-ready.tmp';temp.write_text('GO\n');temp.replace(rt/'touch-ready')
        deadline=time.monotonic()+45
        while p.poll() is None:
            assert 'CASK_TOUCH_FAIL' not in read(module),'compositor fixture failed'
            assert sum(q.stat().st_size for q in (app,driver,module))<limit,'trace bound'
            assert time.monotonic()<deadline,'touch observer runtime timeout'
            time.sleep(.1)
        if p.returncode!=0: runtime_issue=('observer exit',p.returncode)
        # Module checks server focus is cleared on its next timer; no dependence
        # on app log alone.
        deadline=time.monotonic()+4
        while 'CASK_TOUCH_FIXTURE_DONE' not in read(module):
            assert 'CASK_TOUCH_FAIL' not in read(module)
            assert time.monotonic()<deadline,'compositor did not finish'
            time.sleep(.05)
    except AssertionError as e:
        runtime_issue=str(e)
    finally:
        if p.poll() is None:
            os.killpg(p.pid,signal.SIGTERM)
            try:p.wait(timeout=5)
            except sp.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait(timeout=5)
assert sum(q.stat().st_size for q in (app,driver,module))<limit
passed=verify(read(module),read(driver),read(app),abi)
if runtime_issue is not None: print('TOUCH_RUNTIME_FAIL',abi,runtime_issue,flush=True)
sys.exit(0 if passed and runtime_issue is None else 1)
