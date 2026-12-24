"""Drive real kernel ALSA peers and independent PE WinMM observers."""
import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import time

parser = argparse.ArgumentParser()
parser.add_argument('install', type=Path)
parser.add_argument('results', type=Path)
parser.add_argument('--min-free-mib', type=int, default=3072)
args = parser.parse_args()
root, results = args.install.resolve(), args.results.resolve()
work = Path.cwd()
if os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted':
    raise SystemExit('Only hosted diagnostic jobs may run this matrix')
if args.min_free_mib < 1:
    raise SystemExit('Invalid free-space threshold')
# Native peer must remain available throughout these independent bounds.
PEER_READY_TIMEOUT = 10
WINEBOOT_TIMEOUT = 240
WINMM_TIMEOUT = 40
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
            if proc.stat().st_uid != os.getuid():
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
        not stat.S_ISDIR(now.st_mode) or now.st_uid != os.getuid() or
        (now.st_dev, now.st_ino) != owner or not shutil.rmtree.avoids_symlink_attacks):
        raise RuntimeError(f'Unsafe disposable directory identity: {wd}')
    shutil.rmtree(wd)
    if wd.exists() or wd.is_symlink():
        raise RuntimeError(f'Disposable directory still exists: {wd}')

def bounded_wine(argv, cwd, env, **kwargs):
    """Subprocess.run kills and waits its direct child on timeout; server
    generation and any remaining exact-prefix children are checked separately."""
    return subprocess.run(argv, cwd=cwd, env=env, **kwargs)

for bits in (32, 64):
    for mode in ('positive', 'negative'):
        case = f'pe{bits}-{mode}'
        if stop_reason:
            rows.append({'case': case, 'state': 'NOT_RUN', 'reason': stop_reason})
            (results/'matrix.json').write_text(json.dumps(rows, indent=2) + '\n')
            continue
        wd = work / case
        home = wd / 'home'
        prefix = wd / 'prefix'
        env = {**os.environ, 'HOME': str(home), 'WINEPREFIX': str(prefix),
               'WINEDLLOVERRIDES': 'mscoree,mshtml,winemenubuilder.exe=d', 'WINEDEBUG': '-all',
               'WINESERVER': str(root/'bin/wineserver'), 'WINELOADER': str(root/'bin/wine')}
        row = {'case': case, 'state': 'INCOMPLETE', 'phase': 'setup',
               'disk_before': disk()}
        rows.append(row)
        started = time.monotonic()
        peer = None
        owner = None
        wine_started = False
        cleanup_errors = []
        try:
            if (row['disk_before']['available_bytes'] < args.min_free_mib * 1024**2 or
                row['disk_before']['available_inodes'] < 50000):
                raise RuntimeError('Insufficient disk/inodes before fresh prefix')
            wd.mkdir(mode=0o700)  # exist_ok=False: never adopt a preexisting directory
            st = wd.lstat()
            owner = (st.st_dev, st.st_ino)
            home.mkdir(mode=0o700)
            row['phase'] = 'peer_start'
            peer_log = results / f'{case}-peer.log'
            with peer_log.open('w') as log:
                peer = subprocess.Popen([str(work/'peer'), mode], cwd=wd,
                                        stdin=subprocess.PIPE, stdout=log,
                                        stderr=subprocess.STDOUT, text=True)
                deadline = time.monotonic() + PEER_READY_TIMEOUT
                while not peer_log.read_text().startswith('READY '):
                    if peer.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError('ALSA peer not ready')
                    time.sleep(.05)
                row['phase'] = 'wineboot'
                boot_start = time.monotonic()
                wine_started = True
                try:
                    with (results/f'{case}-boot.log').open('w') as boot:
                        bounded_wine([str(root/'bin/wine'), 'wineboot.exe', '-u'],
                                     cwd=wd, env=env, stdout=boot, stderr=subprocess.STDOUT,
                                     check=True, timeout=WINEBOOT_TIMEOUT)
                finally:
                    row['wineboot_seconds'] = round(time.monotonic()-boot_start, 3)
                    row['disk_after_boot'] = disk()
                row['phase'] = 'winmm'
                expected = 0 if mode == 'positive' else 7
                proc = bounded_wine([str(root/'bin/wine'), str(work/f'probe{bits}.exe')],
                                    cwd=wd, env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, timeout=WINMM_TIMEOUT, text=True)
                (results/f'{case}-winmm.log').write_text(proc.stdout)
                row['phase'] = 'peer_finish'
                peer.stdin.close()
                assert peer.wait(timeout=5) == 0
                log_text = peer_log.read_text()
                row['phase'] = 'oracle'
                must = f'observed=004{ "d" if mode == "positive" else "e"}11b5 count=1 invalid=0'
                assert proc.returncode == expected, proc.returncode
                assert f'bits={bits}' in proc.stdout and must in proc.stdout, proc.stdout
                assert ('WINMM_CC_PASS' in proc.stdout) == (expected == 0)
                assert ' 2/16/33' in log_text and f'TX 5/17/{77 if expected == 0 else 78}' in log_text
                assert len([line for line in log_text.splitlines() if line.startswith('RX ')]) == 1
                row.update(state='PASS', phase='completed')
        except (OSError, RuntimeError, AssertionError, subprocess.SubprocessError) as exc:
            row.update(state='FAILED', reason_type=type(exc).__name__, reason=str(exc))
        finally:
            if peer is not None:
                try:
                    if peer.poll() is None:
                        peer.kill()
                    peer.wait(timeout=5)
                except (OSError, subprocess.SubprocessError) as exc:
                    cleanup_errors.append(f'peer shutdown: {type(exc).__name__}: {exc}')
                try:
                    if peer.stdin and not peer.stdin.closed:
                        peer.stdin.close()
                except OSError as exc:
                    cleanup_errors.append(f'peer stdin close: {type(exc).__name__}: {exc}')
            # Kill/wait only this exact fresh prefix, not a global wineserver.
            if wine_started:
                shutdown_log = results/f'{case}-shutdown.log'
                for flag in ('-k', '-w'):
                    try:
                        with shutdown_log.open('a') as log:
                            log.write(f'wineserver {flag}\n')
                            log.flush()
                            shutdown = subprocess.run([str(root/'bin/wineserver'), flag],
                                cwd=wd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                timeout=10)
                        if shutdown.returncode:
                            cleanup_errors.append(f'prefix shutdown {flag}: exit {shutdown.returncode}')
                    except (OSError, subprocess.SubprocessError) as exc:
                        cleanup_errors.append(f'prefix shutdown {flag}: {type(exc).__name__}: {exc}')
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
if len(rows) != 4 or not all(r['state'] == 'PASS' and
                             r.get('prefix_cleanup') == 'REMOVED_AFTER_QUIESCENCE' for r in rows):
    raise SystemExit('MIDI_GATE_FAIL')
print('MIDI_GATE_PASS')
