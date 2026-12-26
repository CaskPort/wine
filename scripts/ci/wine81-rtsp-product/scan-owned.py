#!/usr/bin/env python3
"""Hosted cleanup witness: count only processes matching a private run root."""
import os
from pathlib import Path
import sys


def scan(root):
    prefix=str(root.resolve()).encode()
    # The scanner itself and its sudo/wrapper ancestors know root as an arg.
    exclude=set()
    pid=os.getpid()
    while pid>1:
        exclude.add(pid)
        try:
            status=(Path("/proc")/str(pid)/"status").read_text()
            pid=int(next(line.split()[1] for line in status.splitlines() if line.startswith("PPid:")))
        except (FileNotFoundError,ProcessLookupError):
            break
    matches=set()
    for process in Path("/proc").iterdir():
        if not process.name.isdecimal() or int(process.name) in exclude:
            continue
        try:
            cmd=(process/"cmdline").read_bytes()
            # Don't expose command lines or inspect unrelated environment data.
            if prefix+b"/" in cmd or prefix+b"\0" in cmd:
                matches.add(int(process.name))
                continue
            for name in ("cwd","exe"):
                try:
                    target=os.fsencode(os.readlink(process/name))
                except (FileNotFoundError,ProcessLookupError):
                    continue
                if target==prefix or target.startswith(prefix+b"/"):
                    matches.add(int(process.name))
        except (FileNotFoundError,ProcessLookupError):
            continue
    return len(matches)


if __name__=="__main__":
    if len(sys.argv)!=2 or os.geteuid()!=0:
        raise SystemExit(2)
    root=Path(sys.argv[1]).resolve()
    if not root.is_dir() or not root.name.startswith("rtsp81-private."):
        raise SystemExit(2)
    n=scan(root)
    print(f"RTSP81_OWNED_ROOT_PROCESS_COUNT {n}")
    raise SystemExit(0 if n==0 else 2)
