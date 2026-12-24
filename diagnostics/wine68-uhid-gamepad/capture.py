"""Bounded separate PE stdout protocol and Wine stderr/debug capture."""
import os
import selectors
import subprocess
import threading
import time

def capture_probe(command,cwd,env,stdout_path,debug_path,on_line,stop_generation,timeout):
    """Do not merge pipes. Drain both concurrently until the direct child exits
    and the exact wineserver generation has stopped, then require both EOFs.
    Only complete stdout lines can drive the protocol."""
    primary=None
    shutdown_error=[]
    with stdout_path.open('wb') as out_log,debug_path.open('wb') as err_log:
        proc=subprocess.Popen(command,cwd=cwd,env=env,stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        pending=b''
        with selectors.DefaultSelector() as sel:
            sel.register(proc.stdout,selectors.EVENT_READ,'stdout')
            sel.register(proc.stderr,selectors.EVENT_READ,'stderr')
            for pipe in (proc.stdout,proc.stderr):
                os.set_blocking(pipe.fileno(),False)
            def pump(wait,active):
                nonlocal pending
                events=sel.select(wait)
                for key,_ in events:
                    try:
                        chunk=os.read(key.fileobj.fileno(),65536)
                    except BlockingIOError:
                        continue
                    if not chunk:
                        sel.unregister(key.fileobj)
                        key.fileobj.close()
                        continue
                    log=out_log if key.data=='stdout' else err_log
                    log.write(chunk);log.flush()
                    if key.data=='stdout' and active:
                        pending+=chunk
                        if len(pending)>1024*1024 and b'\n' not in pending:
                            raise RuntimeError('Unbounded PE stdout protocol line')
                        while b'\n' in pending:
                            line,pending=pending.split(b'\n',1)
                            on_line(line.rstrip(b'\r'),proc)
                return bool(events)
            try:
                deadline=time.monotonic()+timeout
                while proc.poll() is None:
                    remaining=deadline-time.monotonic()
                    if remaining<=0:raise RuntimeError('PE lifecycle timeout')
                    pump(min(remaining,.25),True)
                # Consume queued child stdout before closing its protocol.
                # A background Wine service may retain an open pipe.
                end=time.monotonic()+1
                while time.monotonic()<end and pump(0,True):
                    pass
            except (OSError,RuntimeError,AssertionError,subprocess.SubprocessError) as exc:
                primary=exc
            finally:
                if proc.poll() is None:proc.kill()
                exitcode=proc.wait(timeout=5)
                if not proc.stdin.closed:proc.stdin.close()
            # Shutdown may itself write Wine debug output on inherited pipes.
            # Run bounded exact-prefix shutdown independently while draining
            # both streams; don't close or truncate logs before their EOF.
            def shutdown():
                try:stop_generation()
                except Exception as exc:shutdown_error.append(exc)
            worker=threading.Thread(target=shutdown,daemon=True)
            worker.start()
            deadline=time.monotonic()+35
            while worker.is_alive() or sel.get_map():
                remaining=deadline-time.monotonic()
                if remaining<=0:
                    shutdown_error.append(RuntimeError('Shutdown/log EOF drain timeout'))
                    break
                pump(min(remaining,.25),False)
            worker.join(timeout=0)
            for pipe in (proc.stdout,proc.stderr):
                if not pipe.closed:pipe.close()
    if primary is not None:
        if shutdown_error:
            raise RuntimeError(f'{type(primary).__name__}: {primary}; shutdown/drain: {shutdown_error[0]}') from primary
        raise primary
    if shutdown_error:
        raise RuntimeError(f'PE exit={exitcode}; shutdown/drain: {shutdown_error[0]}') from shutdown_error[0]
    return exitcode

def validate_stdout(text,bits,serial,states):
    """Require intact protocol lines; never reconstruct a fragmented marker."""
    lines=text.splitlines()
    for marker in (f'bits={bits}',f'DINPUT_IDENTITY_PASS VID=f123 PID=c402 serial={serial}',
                   'DINPUT_CAPS_PASS axes=2 buttons=4','DINPUT_GAMEPAD_PASS'):
        if lines.count(marker)!=1:
            raise RuntimeError(f'Missing or duplicate exact stdout marker: {marker}')
    if [line for line in lines if line.startswith('DINPUT_STEP_READY ')]!=[
            f'DINPUT_STEP_READY {i}' for i in range(len(states))]:
        raise RuntimeError('Incomplete/malformed readiness sequence')
    if [line for line in lines if line.startswith('DINPUT_STATE_PASS ')]!=[
            f'DINPUT_STATE_PASS {i} {x} {y} {mask}' for i,(x,y,mask) in enumerate(states)]:
        raise RuntimeError('Incomplete/malformed DirectInput state sequence')
