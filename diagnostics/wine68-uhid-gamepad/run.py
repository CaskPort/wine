"""Drive real UHID gamepad and independent PE32/64 DirectInput observers."""
import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import time
from peers import Fixture, STATES
from selector import SELECTION,prepare,validate_route
from capture import capture_probe,validate_stdout

parser = argparse.ArgumentParser()
parser.add_argument('install', type=Path)
parser.add_argument('results', type=Path)
parser.add_argument('--min-free-mib', type=int, default=3072)
args = parser.parse_args()
root, results = args.install.resolve(), args.results.resolve()
work = Path.cwd()
if (os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted' or
    os.environ.get('CASK_UHID_GUEST') != '1' or os.getuid() != 0 or
    Path('/kernel-version').read_text().strip() != os.uname().release or
    set(os.listdir('/sys/class/net')) != {'lo'}):
    raise SystemExit('Only isolated hosted guest may supervise this matrix')
guest_uid=65534
guest_user=['setpriv','--reuid=65534','--regid=65534','--clear-groups']
auth=Path(os.environ['XAUTHORITY'])
if not auth.is_file():
    raise SystemExit('Missing private guest Xauth cookie')
if args.min_free_mib < 1:
    raise SystemExit('Invalid free-space threshold')
# Native peer must remain available throughout these independent bounds.
PEER_READY_TIMEOUT = 10
WINEBOOT_TIMEOUT = 240
PE_LIFECYCLE_TIMEOUT = 90
rows = []
stop_reason = None

def disk():
    fs = os.statvfs(work)
    return {'available_bytes': fs.f_bavail * fs.f_frsize,
            'available_inodes': fs.f_favail}

def matching_processes(prefix):
    """No stale Wine child carrying exactly this disposable prefix."""
    needle = os.fsencode(f'WINEPREFIX={prefix}')
    pids = []
    for proc in Path('/proc').iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            if proc.stat().st_uid != guest_uid:
                continue
            if needle in (proc/'environ').read_bytes().split(b'\0'):
                pids.append(int(proc.name))
        except (FileNotFoundError, ProcessLookupError):
            pass  # raced with an exited process
    return sorted(pids)

def remove_owned_case(wd, owner, case):
    # No globbing, no user input, no symlink traversal, no install path.
    now = wd.lstat()
    if (wd.parent != work or wd.name != case or wd.resolve() != wd or
        root.is_relative_to(wd) or results.is_relative_to(wd) or
        not stat.S_ISDIR(now.st_mode) or now.st_uid != guest_uid or
        (now.st_dev, now.st_ino) != owner or not shutil.rmtree.avoids_symlink_attacks):
        raise RuntimeError(f'Unsafe disposable directory identity: {wd}')
    shutil.rmtree(wd)
    if wd.exists() or wd.is_symlink():
        raise RuntimeError(f'Disposable directory still exists: {wd}')

def bounded_wine(argv, cwd, env, **kwargs):
    """Subprocess.run kills and waits its direct child on timeout; server
    generation and any remaining exact-prefix children are checked separately."""
    return subprocess.run(guest_user+argv, cwd=cwd, env=env, **kwargs)

for bits in (32,):
    for mode in ('gamepad',):
        case = f'pe{bits}-{mode}' 
        if stop_reason:
            rows.append({'case': case, 'state': 'NOT_RUN', 'reason': stop_reason})
            (results/'matrix.json').write_text(json.dumps(rows, indent=2) + '\n')
            continue
        wd = work / case
        home = wd / 'home'
        prefix = wd / 'prefix'
        serial='CaskGamepad-'+case
        env = {**os.environ, 'HOME': str(home), 'WINEPREFIX': str(prefix),
               'XAUTHORITY': str(home/'xauth'),
               'WINEDLLOVERRIDES': 'mscoree,mshtml,winemenubuilder.exe=d', 'WINEDEBUG': '-all,+hid',
               'WINESERVER': str(root/'bin/wineserver'), 'WINELOADER': str(root/'bin/wine')}
        # Do not inherit an unrelated selector into this isolated test.
        env.pop('PROTON_ENABLE_HIDRAW',None)
        env.pop('PROTON_DISABLE_HIDRAW',None)
        row = {'case': case, 'state': 'INCOMPLETE', 'phase': 'setup',
               'disk_before': disk()}
        rows.append(row)
        started = time.monotonic()
        fixtures = []
        owner = None
        wine_started = False
        generation_shutdown_attempted = False
        generation_stopped = False
        cleanup_errors = []
        try:
            if (row['disk_before']['available_bytes'] < args.min_free_mib * 1024**2 or
                row['disk_before']['available_inodes'] < 50000):
                raise RuntimeError('Insufficient disk/inodes before fresh prefix')
            wd.mkdir(mode=0o700)  # exist_ok=False: never adopt a preexisting directory
            st = wd.lstat()
            owner = (st.st_dev, st.st_ino)
            home.mkdir(mode=0o700)
            os.chown(wd,guest_uid,guest_uid)
            os.chown(home,guest_uid,guest_uid)
            shutil.copyfile(auth,home/'xauth')
            os.chown(home/'xauth',guest_uid,guest_uid)
            (home/'xauth').chmod(0o600)
            if any(Path('/dev').glob('hidraw*')):
                raise RuntimeError('Unexpected hidraw device before fresh prefix setup')
            row['phase']='wineboot'
            boot_start=time.monotonic()
            wine_started=True
            try:
                with (results/f'{case}-boot.log').open('w') as boot:
                    bounded_wine([str(root/'bin/wine'),'wineboot.exe','-u'],
                                 cwd=wd,env=env,stdout=boot,stderr=subprocess.STDOUT,
                                 check=True,timeout=WINEBOOT_TIMEOUT)
            finally:
                row['wineboot_seconds']=round(time.monotonic()-boot_start,3)
                row['disk_after_boot']=disk()
            row['phase']='fixture_registry_selector'
            registry_log=results/f'{case}-registry.log'
            generation_log=results/f'{case}-generation-stop.log'
            def run_registry(argv):
                completed=bounded_wine([str(root/'bin/wine'),*argv],cwd=wd,env=env,
                                       stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                       timeout=30,text=True)
                with registry_log.open('a') as log:
                    log.write(f'{argv!r} rc={completed.returncode}\n{completed.stdout}\n')
                completed.check_returncode()
                return completed.stdout
            def stop_generation(flag):
                with generation_log.open('a') as log:
                    log.write(f'wineserver {flag}\n');log.flush()
                    subprocess.run(guest_user+[str(root/'bin/wineserver'),flag],cwd=wd,env=env,
                                   stdout=log,stderr=subprocess.STDOUT,timeout=10,check=True)
            def check_quiescent():
                deadline=time.monotonic()+3
                pids=matching_processes(prefix)
                while pids and time.monotonic()<deadline:
                    time.sleep(.1);pids=matching_processes(prefix)
                if pids: raise RuntimeError(f'Old WineBus generation still active: {pids}')
            prepare(run_registry,stop_generation,check_quiescent)
            row['backend_selection']=SELECTION
            row['generation_before_fixture']='STOPPED_AFTER_EXACT_REGISTRY_QUERY'
            row['phase']='fixture_start'
            pad=Fixture(serial,results/f'{case}-fixture.log');fixtures.append(pad)
            row['phase']='wine_directinput'
            probe_log=results/f'{case}-wine-hid.log'
            debug_log=results/f'{case}-wine-debug.log'
            command=guest_user+[str(root/'bin/wine'),str(work/f'probe{bits}.exe'),serial]
            progress={'phase':0,'generation_shutdown_attempted':False,'generation_stopped':False}
            def on_line(line,proc):
                if line.startswith(b'DINPUT_STEP_READY '):
                    phase=progress['phase']
                    assert phase<3 and line==f'DINPUT_STEP_READY {phase}'.encode()
                    pad.send(phase)
                    proc.stdin.write(f'STEP {phase}\n'.encode());proc.stdin.flush()
                    progress['phase']+=1
            def post_probe_shutdown():
                progress['generation_shutdown_attempted']=True
                stop_generation('-k')
                stop_generation('-w')
                check_quiescent()
                progress['generation_stopped']=True
            try:
                exitcode=capture_probe(command,wd,env,probe_log,debug_log,on_line,
                                       post_probe_shutdown,PE_LIFECYCLE_TIMEOUT)
            finally:
                generation_shutdown_attempted=progress['generation_shutdown_attempted']
                generation_stopped=progress['generation_stopped']
            if exitcode!=0 or progress['phase']!=3:
                raise RuntimeError(f'PE DirectInput exit={exitcode}, completed steps={progress["phase"]}/3')
            row['capture']='SEPARATE_STDOUT_STDERR_EOF_AFTER_QUIESCENCE'
            row['phase']='oracle'
            text=probe_log.read_text()
            validate_stdout(text,bits,serial,STATES)
            # Fresh WineBus generation must apply exact per-device selector,
            # accept the raw device as a PDO, and expose the HID serial.
            validate_route(debug_log.read_text(),pad.raw)
            pad.stop()
            row.update(state='PASS',phase='completed')
        except (OSError, RuntimeError, AssertionError, subprocess.SubprocessError) as exc:
            row.update(state='FAILED', reason_type=type(exc).__name__, reason=str(exc))
        finally:
            for fixture in fixtures:
                try:
                    fixture.abort()
                except (OSError,subprocess.SubprocessError) as exc:
                    cleanup_errors.append(f'fixture shutdown: {type(exc).__name__}: {exc}')
            # Kill/wait only this exact fresh prefix, not a global wineserver.
            if generation_shutdown_attempted and not generation_stopped:
                cleanup_errors.append('post-probe Wine generation/log shutdown not proven')
            if wine_started and not generation_shutdown_attempted:
                shutdown_log = results/f'{case}-shutdown.log'
                for flag in ('-k', '-w'):
                    try:
                        with shutdown_log.open('a') as log:
                            log.write(f'wineserver {flag}\n')
                            log.flush()
                            shutdown = subprocess.run(guest_user+[str(root/'bin/wineserver'), flag],
                                cwd=wd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                timeout=10)
                        if shutdown.returncode:
                            cleanup_errors.append(f'prefix shutdown {flag}: exit {shutdown.returncode}')
                    except (OSError, subprocess.SubprocessError) as exc:
                        cleanup_errors.append(f'prefix shutdown {flag}: {type(exc).__name__}: {exc}')
            if any(Path('/dev').glob('hidraw*')):
                cleanup_errors.append('fixture hidraw node remains after peer shutdown')
            if owner is not None and not cleanup_errors:
                try:
                    deadline = time.monotonic()+3
                    pids = matching_processes(prefix)
                    while pids and time.monotonic() < deadline:
                        time.sleep(.1)
                        pids = matching_processes(prefix)
                    if pids:
                        raise RuntimeError(f'Exact-prefix processes still live: {pids}')
                    row['disk_before_cleanup'] = disk()
                    remove_owned_case(wd, owner, case)
                    row['prefix_cleanup'] = 'REMOVED_AFTER_QUIESCENCE'
                    row['disk_after_cleanup'] = disk()
                except (OSError, RuntimeError) as exc:
                    cleanup_errors.append(f'disposable prefix cleanup: {type(exc).__name__}: {exc}')
            if cleanup_errors:
                row['cleanup_errors'] = cleanup_errors
                row['prefix_cleanup'] = 'NOT_PROVEN'
                stop_reason = 'Previous disposable prefix shutdown/removal could not be verified'
                if row['state'] != 'FAILED':
                    row.update(state='FAILED', phase='cleanup',
                               reason_type='CleanupError', reason=cleanup_errors[0])
            elif owner is None and row['state'] == 'FAILED':
                stop_reason = 'Fresh disposable prefix setup was not safe or available'
            row['elapsed_seconds'] = round(time.monotonic()-started,3)
            (results/'matrix.json').write_text(json.dumps(rows, indent=2) + '\n')
if len(rows) != 1 or not all(r['state'] == 'PASS' and
                             r.get('prefix_cleanup') == 'REMOVED_AFTER_QUIESCENCE' for r in rows):
    raise SystemExit('UHID_GAMEPAD_GATE_FAIL')
print('UHID_GAMEPAD_GATE_PASS')
