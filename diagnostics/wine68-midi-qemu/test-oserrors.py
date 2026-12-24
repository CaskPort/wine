"""Synthetic error, quiescence, and safe-path controls; no Wine/ALSA runtime."""
import ast
import json
import re
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

script=Path(__file__).with_name('run.py').resolve()
cases=['pe32-positive','pe32-negative','pe64-positive','pe64-negative']
# Prevent future timeout changes from silently killing the real native peer
# during prefix setup, before a WinMM probe can enumerate its port.
budget={node.targets[0].id: ast.literal_eval(node.value)
        for node in ast.parse(script.read_text()).body
        if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)
        and node.targets[0].id in {'PEER_READY_TIMEOUT','WINEBOOT_TIMEOUT','WINMM_TIMEOUT'}}
assert set(budget)=={'PEER_READY_TIMEOUT','WINEBOOT_TIMEOUT','WINMM_TIMEOUT'}
peer_source=script.with_name('peer.c').read_text()
peer_ms=int(re.search(r'^#define PEER_WAIT_MS (\d+)$',peer_source,re.M).group(1))
assert peer_ms >= (sum(budget.values())+20)*1000
assert 'poll(descriptors, num, (int)(deadline-now))' in peer_source
print('PEER_PREFIX_WAIT_BUDGET_PASS')

def setup(root, wine, server, deny=False):
    install=root/'install68'
    (install/'bin').mkdir(parents=True)
    for n, text in [('wine',wine),('wineserver',server)]:
        p=install/'bin'/n
        p.write_text('#!/bin/sh\n'+text+'\n')
        p.chmod(0 if deny else 0o700)
    work=root/'test'
    work.mkdir()
    results=root/'results'
    results.mkdir()
    peer=work/'peer'
    peer.write_text('#!/bin/sh\nprintf "READY synthetic-unit-only\\n"\nread -r line\n')
    peer.chmod(0o700)
    return install,work,results

# Unit tests execute on a shared host with unrelated same-UID processes, unlike
# the guest. Inject only the proc DIRECTORY ENUMERATION in this test subprocess
# (not run.py). Keep real stat/read_bytes for the deliberately started child.
# An explicit inaccessible unrelated fixture tests that fail-closed behavior.
SCOPED_PROC = r"""
import pathlib, runpy, sys
from pathlib import Path
script, scenario, *args = sys.argv[1:]
work = Path.cwd()
original_iterdir = Path.iterdir
original_read_bytes = Path.read_bytes
fixture = work/'proc-fixture'/'999999'
def scoped_iterdir(path):
    if path != Path('/proc'):
        return original_iterdir(path)
    entries = []
    for case in ('pe32-positive','pe32-negative','pe64-positive','pe64-negative'):
        pid_file = work/case/'home/child.pid'
        if pid_file.exists():
            entries.append(Path('/proc')/str(int(pid_file.read_text())))
    if scenario == 'inaccessible':
        entries.append(fixture)
    return iter(entries)
def scoped_read_bytes(path):
    if scenario == 'inaccessible' and path == fixture/'environ':
        raise PermissionError(13, 'Permission denied', str(path))
    return original_read_bytes(path)
Path.iterdir = scoped_iterdir
Path.read_bytes = scoped_read_bytes
sys.argv = [script,*args]
runpy.run_path(script,run_name='__main__')
"""

def run(install,work,results,scenario='isolated'):
    result=subprocess.run([sys.executable,'-c',SCOPED_PROC,str(script),scenario,
                           str(install),str(results),'--min-free-mib','1'],
                          cwd=work,env={**os.environ,'RUNNER_ENVIRONMENT':'github-hosted'},
                          capture_output=True,text=True,timeout=25)
    assert result.returncode!=0, result
    assert 'MIDI_GATE_FAIL' in result.stderr and 'Traceback' not in result.stderr, result.stderr
    rows=json.loads((results/'matrix.json').read_text())
    assert [r['case'] for r in rows]==cases
    return rows

with tempfile.TemporaryDirectory(prefix='midi-oserror-unit-') as td:
    install,work,results=setup(Path(td),'exit 0','exit 0',deny=True)
    rows=run(install,work,results)
    row=rows[0]
    assert row['state']=='FAILED' and row['phase']=='wineboot'
    assert row['reason_type']=='PermissionError'
    assert 'bin/wine' in row['reason'] and 'Permission denied' in row['reason']
    assert [r['state'] for r in rows[1:]]==['NOT_RUN']*3
    assert len(row['cleanup_errors'])==2
    assert all('bin/wineserver' in e and 'PermissionError' in e for e in row['cleanup_errors'])
    assert (work/cases[0]).is_dir()
    assert all(not (work/case).exists() for case in cases[1:])
    print('OSERROR_MATRIX_PRESERVES_STARTUP_AND_CLEANUP 4/4')

with tempfile.TemporaryDirectory(prefix='midi-cleanup-unit-') as td:
    root=Path(td)
    sentinel=root/'outside'
    sentinel.write_text('untouched')
    install,work,results=setup(root,f'ln -s "{sentinel}" "$HOME/link"; exit 42','exit 0')
    rows=run(install,work,results)
    for row in rows:
        assert row['state']=='FAILED' and row['phase']=='wineboot'
        assert row['prefix_cleanup']=='REMOVED_AFTER_QUIESCENCE', row
        assert 'disk_before_cleanup' in row and 'disk_after_cleanup' in row
        shutdown=(results/f"{row['case']}-shutdown.log").read_text()
        assert shutdown.count('wineserver -k')==1 and shutdown.count('wineserver -w')==1
    assert all(not (work/case).exists() for case in cases)
    assert sentinel.read_text()=='untouched'
    assert (install/'bin/wine').is_file()
    print('FRESH_QUIESCENT_CLEANUP 4/4')

with tempfile.TemporaryDirectory(prefix='midi-preexisting-unit-') as td:
    install,work,results=setup(Path(td),'exit 0','exit 0')
    preexisting=work/cases[0]
    preexisting.mkdir()
    sentinel=preexisting/'untouched'
    sentinel.write_text('present before test')
    rows=run(install,work,results)
    assert rows[0]['reason_type']=='FileExistsError'
    assert [r['state'] for r in rows[1:]]==['NOT_RUN']*3
    assert sentinel.read_text()=='present before test'
    print('PREEXISTING_DIRECTORY_PRESERVED')

with tempfile.TemporaryDirectory(prefix='midi-live-child-unit-') as td:
    install,work,results=setup(Path(td),
        'sleep 30 </dev/null >/dev/null 2>&1 & echo "$!" > "$HOME/child.pid"; exit 42','exit 0')
    try:
        rows=run(install,work,results)
        assert rows[0]['prefix_cleanup']=='NOT_PROVEN'
        assert any('Exact-prefix processes still live' in e for e in rows[0]['cleanup_errors']), rows
        assert [r['state'] for r in rows[1:]]==['NOT_RUN']*3
        assert (work/cases[0]).exists()
        print('LIVE_PREFIX_CHILD_PREVENTS_DELETION')
    finally:
        # Only the child deliberately started in this synthetic unit.
        pid_file=work/cases[0]/'home/child.pid'
        if pid_file.exists():
            try:
                os.kill(int(pid_file.read_text()),signal.SIGTERM)
            except ProcessLookupError:
                pass

# Even if the inaccessible process is actually unrelated, the real scan
# cannot establish that fact; the production code must leave the prefix intact.
with tempfile.TemporaryDirectory(prefix='midi-inaccessible-proc-unit-') as td:
    install,work,results=setup(Path(td),'exit 42','exit 0')
    fixture=work/'proc-fixture'/'999999'
    fixture.mkdir(parents=True)
    (fixture/'environ').write_bytes(b'WINEPREFIX=/unrelated\0')
    rows=run(install,work,results,scenario='inaccessible')
    assert rows[0]['prefix_cleanup']=='NOT_PROVEN'
    assert rows[0]['reason_type']=='CalledProcessError'
    assert any('disposable prefix cleanup: PermissionError' in e and '999999/environ' in e
               for e in rows[0]['cleanup_errors']), rows
    assert [r['state'] for r in rows[1:]]==['NOT_RUN']*3
    assert (work/cases[0]).is_dir()
    assert (fixture/'environ').read_bytes()==b'WINEPREFIX=/unrelated\0'
    print('INACCESSIBLE_UNRELATED_PROC_FAILS_CLOSED')
