#!/usr/bin/env python3
"""Capture bounded evidence, signal direct exit, and never wait indefinitely for inherited pipes."""
import json, os, pathlib, selectors, subprocess, sys, time

def write_status(path, data):
    # Atomic publication: shell may read/act on the direct-exit marker.
    tmp=path.with_name(path.name+".tmp")
    with tmp.open("x") as f:
        f.write(json.dumps(data)+"\n")
    os.replace(tmp,path)

def main():
    if len(sys.argv)<7 or sys.argv[5]!="--":
        return 2
    path=pathlib.Path(sys.argv[1])
    cap=int(sys.argv[2])
    direct_limit=float(sys.argv[3])
    post_limit=float(sys.argv[4])
    if not (1<=cap<=16*1024*1024 and 0.1<=direct_limit<=180 and 0.1<=post_limit<=90):
        return 2
    cmd=sys.argv[6:]
    total=written=0
    raw=None
    exit_at=None
    eof=False
    direct_timeout=False
    retained=False
    started=time.monotonic()
    status_path=path.with_name(path.name+".status")
    exit_path=path.with_name(path.name+".exit")
    process=None
    error=None
    with path.open("xb", buffering=0) as out, selectors.DefaultSelector() as selector:
        try:
            process=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT,close_fds=True)
            fd=process.stdout.fileno()
            os.set_blocking(fd,False)
            selector.register(fd,selectors.EVENT_READ)
            while True:
                now=time.monotonic()
                if exit_at is None:
                    raw=process.poll()
                    if raw is None and now-started>=direct_limit:
                        # Only signal the explicitly owned direct command.
                        # The caller independently quiesces its private Wine server.
                        direct_timeout=True
                        process.terminate()
                        try: raw=process.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            try: raw=process.wait(timeout=1)
                            except subprocess.TimeoutExpired: raw=None
                    if raw is not None or direct_timeout:
                        exit_at=time.monotonic()
                        write_status(exit_path,dict(producer_raw=raw,direct_timeout=direct_timeout))
                if exit_at is not None:
                    if eof: break
                    if now-exit_at>=post_limit:
                        retained=True
                        break
                if eof:
                    time.sleep(.05)
                    continue
                for key,_ in selector.select(.05):
                    try: block=os.read(key.fd,65536)
                    except BlockingIOError: continue
                    if not block:
                        selector.unregister(key.fd);eof=True
                        continue
                    total+=len(block)
                    keep=block[:cap-written]
                    if keep:
                        out.write(keep)
                        written+=len(keep)
        except (OSError,subprocess.SubprocessError) as exc:
            error=type(exc).__name__
            if process is not None and process.poll() is None:
                # The shell still observes our result and quiesces the exact prefix.
                process.terminate()
                try: raw=process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    process.kill()
                    try: raw=process.wait(timeout=1)
                    except subprocess.TimeoutExpired: raw=None
            if not exit_path.exists():
                write_status(exit_path,dict(producer_raw=raw,direct_timeout=direct_timeout,error=error))
        finally:
            if process is not None and process.stdout is not None:
                process.stdout.close()
    overflow=total>cap
    complete=eof and not retained and not direct_timeout and error is None and raw is not None and not overflow
    code=raw if raw is not None and raw>=0 else (128-raw if raw is not None else None)
    write_status(status_path,dict(producer_raw=raw,producer_exit=code,capture_complete=complete,
        overflow=overflow,direct_timeout=direct_timeout,timeout_wrapper_exit=(pathlib.Path(cmd[0]).name=="timeout" and code in (124,137)),
        retained_pipe=retained,error=error,
        bytes_read=total,bytes_written=written,cap=cap,post_exit_limit=post_limit))
    if not complete:
        print(f"SDL_CAPTURE_INCOMPLETE direct={code} overflow={overflow} timeout={direct_timeout} retained_pipe={retained} error={error}",file=sys.stderr)
        return 98
    return code

if __name__=="__main__":sys.exit(main())
