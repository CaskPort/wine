"""Synthetic process-start/cleanup error propagation, no ALSA or Wine runtime."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

script=Path(__file__).with_name('run.py').resolve()
with tempfile.TemporaryDirectory(prefix='midi-oserror-unit-') as td:
    root=Path(td)
    install=root/'install68'
    (install/'bin').mkdir(parents=True)
    for n in ('wine','wineserver'):
        p=install/'bin'/n
        p.write_text('#!/bin/sh\nexit 0\n')
        p.chmod(0)
    work=root/'test'
    work.mkdir()
    results=root/'results'
    results.mkdir()
    peer=work/'peer'
    peer.write_text('#!/bin/sh\nprintf "READY synthetic-unit-only\\n"\nread -r line\n')
    peer.chmod(0o700)
    result=subprocess.run([sys.executable,str(script),str(install),str(results)],
                          cwd=work,env={**os.environ,'RUNNER_ENVIRONMENT':'github-hosted'},
                          capture_output=True,text=True,timeout=15)
    assert result.returncode!=0
    assert 'MIDI_GATE_FAIL' in result.stderr and 'Traceback' not in result.stderr
    rows=json.loads((results/'matrix.json').read_text())
    assert [r['case'] for r in rows]==[
        'pe32-positive','pe32-negative','pe64-positive','pe64-negative']
    for row in rows:
        assert row['state']=='FAILED' and row['phase']=='wineboot'
        assert row['reason_type']=='PermissionError'
        assert 'bin/wine' in row['reason'] and 'Permission denied' in row['reason']
        assert any('prefix shutdown: PermissionError' in e and 'bin/wineserver' in e
                   for e in row['cleanup_errors'])
    print('OSERROR_MATRIX_PRESERVES_STARTUP_AND_CLEANUP 4/4')
