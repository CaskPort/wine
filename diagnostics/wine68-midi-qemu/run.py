"""Drive real kernel ALSA peers and separately built PE WinMM observers."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

parser = argparse.ArgumentParser()
parser.add_argument('install', type=Path)
parser.add_argument('results', type=Path)
args = parser.parse_args()
root, results = args.install.resolve(), args.results.resolve()
work = Path.cwd()
if os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted':
    raise SystemExit('Only hosted diagnostic jobs may run this matrix')
rows = []
for bits in (32, 64):
    for mode in ('positive', 'negative'):
        case = f'pe{bits}-{mode}'
        wd = work / case
        home = wd / 'home'
        env = {**os.environ, 'HOME': str(home), 'WINEPREFIX': str(wd/'prefix'),
               'WINEDLLOVERRIDES': 'mscoree,mshtml,winemenubuilder.exe=d', 'WINEDEBUG': '-all',
               'WINESERVER': str(root/'bin/wineserver'), 'WINELOADER': str(root/'bin/wine')}
        row = {'case': case, 'state': 'INCOMPLETE', 'phase': 'setup'}
        rows.append(row)
        peer = None
        cleanup_errors = []
        try:
            wd.mkdir()
            home.mkdir()
            row['phase'] = 'peer_start'
            peer_log = results / f'{case}-peer.log'
            with peer_log.open('w') as log:
                peer = subprocess.Popen([str(work/'peer'), mode], cwd=wd,
                                        stdin=subprocess.PIPE, stdout=log,
                                        stderr=subprocess.STDOUT, text=True)
                deadline = time.monotonic() + 10
                while not peer_log.read_text().startswith('READY '):
                    if peer.poll() is not None or time.monotonic() >= deadline:
                        raise RuntimeError('ALSA peer not ready')
                    time.sleep(.05)
                row['phase'] = 'wineboot'
                with (results/f'{case}-boot.log').open('w') as boot:
                    subprocess.run([str(root/'bin/wine'), 'wineboot.exe', '-u'],
                                   cwd=wd, env=env, stdout=boot, stderr=subprocess.STDOUT,
                                   check=True, timeout=120)
                row['phase'] = 'winmm'
                expected = 0 if mode == 'positive' else 7
                proc = subprocess.run([str(root/'bin/wine'), str(work/f'probe{bits}.exe')],
                                      cwd=wd, env=env, stdout=subprocess.PIPE,
                                      stderr=subprocess.STDOUT, timeout=25, text=True)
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
            try:
                shutdown = subprocess.run([str(root/'bin/wineserver'), '-k'], cwd=wd, env=env,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          timeout=10)
                if shutdown.returncode:
                    cleanup_errors.append(f'prefix shutdown: exit {shutdown.returncode}')
            except (OSError, subprocess.SubprocessError) as exc:
                cleanup_errors.append(f'prefix shutdown: {type(exc).__name__}: {exc}')
            if cleanup_errors:
                row['cleanup_errors'] = cleanup_errors
                if row['state'] != 'FAILED':
                    row.update(state='FAILED', phase='cleanup',
                               reason_type='CleanupError', reason=cleanup_errors[0])
            (results/'matrix.json').write_text(json.dumps(rows, indent=2) + '\n')
if len(rows) != 4 or not all(r['state'] == 'PASS' for r in rows):
    raise SystemExit('MIDI_GATE_FAIL')
print('MIDI_GATE_PASS')
