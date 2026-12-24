"""Synthetic capture unit: no Wine, no HID device; actual old logs optional."""
import os
from pathlib import Path
import sys
import tempfile
import time
from capture import capture_probe,validate_stdout

states=((127,-127,9),(-127,127,2),(0,0,0))
serial='CaskGamepad-pe32-gamepad'
with tempfile.TemporaryDirectory() as td:
    d=Path(td)
    # Producer intentionally splits the exact marker around a large unrelated
    # debug write, emits fake protocol on stderr, and leaves a descendant
    # writing delayed stderr after PE exit. Both pipes must be drained.
    producer=r"""
import os,subprocess,sys,time
os.write(1,b'bits=32\nD')
os.write(2,b'00a0:trace:hid:pdo_close mixed\n'+b'X'*200000+b'\nDINPUT_STEP_READY 9\n')
os.write(1,b'INPUT_IDENTITY_PASS VID=f123 PID=c402 serial=CaskGamepad-pe32-gamepad\n')
os.write(1,b'DINPUT_CAPS_PASS axes=2 buttons=4\n')
for i,state in enumerate([(127,-127,9),(-127,127,2),(0,0,0)]):
    os.write(1,f'DINPUT_STEP_READY {i}\n'.encode())
    assert sys.stdin.readline().strip()==f'STEP {i}'
    os.write(1,f'DINPUT_STATE_PASS {i} {state[0]} {state[1]} {state[2]}\n'.encode())
os.write(1,b'DINPUT_GAMEPAD_PASS\n')
subprocess.Popen([sys.executable,'-c','import os,time;time.sleep(.3);os.write(2,b"late-service-debug\\n")'])
"""
    phases=[];shutdown=[]
    def line(value,p):
        if value.startswith(b'DINPUT_STEP_READY '):
            i=int(value.split()[-1])
            assert i==len(phases)
            phases.append(i)
            p.stdin.write(f'STEP {i}\n'.encode());p.stdin.flush()
    def stop():
        shutdown.append('stopped')
        time.sleep(.4)
    code=capture_probe([sys.executable,'-c',producer],d,os.environ.copy(),
                       d/'stdout',d/'debug',line,stop,10)
    assert code==0 and phases==[0,1,2] and shutdown==['stopped']
    validate_stdout((d/'stdout').read_text(),32,serial,states)
    err=(d/'debug').read_bytes()
    assert err.count(b'X'*200000)==1 and b'late-service-debug\n' in err
    assert b'DINPUT_STEP_READY 9\n' in err and b'DINPUT_STEP_READY 9\n' not in (d/'stdout').read_bytes()
    print('SEPARATE_CAPTURE_BACKPRESSURE_AND_LATE_EOF_PASS')
    merged=(d/'stdout').read_text().replace('DINPUT_IDENTITY_PASS',
              'D00a0:trace:hid:pdo_close mixed\nINPUT_IDENTITY_PASS')
    try:validate_stdout(merged,32,serial,states)
    except RuntimeError:pass
    else:raise AssertionError('Accepted split merged identity')
    print('INTERLEAVED_IDENTITY_FAILS_CLOSED')
    try:validate_stdout((d/'stdout').read_text().replace('DINPUT_GAMEPAD_PASS','DINPUT_GAMEPAD_PASS\nDINPUT_GAMEPAD_PASS'),32,serial,states)
    except RuntimeError:pass
    else:raise AssertionError('Accepted duplicate marker')
    print('DUPLICATE_PROTOCOL_MARKER_REJECTED')
    # Child failure must propagate even if shutdown runs and pipes have EOF.
    stopped=[]
    code=capture_probe([sys.executable,'-c','import sys;sys.exit(7)'],d,os.environ.copy(),
                       d/'fail-out',d/'fail-err',lambda *_:None,lambda:stopped.append(True),5)
    assert code==7 and stopped==[True]
    print('PE_EXIT_AND_SHUTDOWN_PROOF_PASS')
if len(sys.argv)>1:
    old=Path(sys.argv[1]).read_text()
    assert 'D00a0:trace:hid:pdo_close' in old and 'INPUT_IDENTITY_PASS VID=f123 PID=c402 serial=CaskGamepad-pe32-gamepad' in old
    try:validate_stdout(old,32,serial,states)
    except RuntimeError as e:assert 'IDENTITY' in str(e)
    else:raise AssertionError('Accepted actual old merged log')
    if len(sys.argv)>2:
        validate_stdout(Path(sys.argv[2]).read_text(),64,'CaskGamepad-pe64-gamepad',states)
    print('ACTUAL_OLD_PE32_REJECTED_PE64_MARKERS_INTACT')
