#!/usr/bin/env python3
"""Private stream projection of one synthetic fixture's terminal GetMessage call."""
from collections import deque
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import time

SENTINEL = 0xE000CA5C
DOS = {"NO_SUCH_FILE": 2, "OBJECT_NAME_NOT_FOUND": 2}
DISPATCH_OK = {"0", "PENDING", "BUFFER_OVERFLOW"}
ID = rb"([0-9a-f]{4,8})"
INIT = re.compile(rb"^" + ID + rb": init_first_thread\(\) = 0 \{ pid=" + ID + rb", tid=" + ID + rb"[, }]")
MARK = re.compile(
    rb"^PE_QUEUE_(BEGIN|END) pid=" + ID + rb" tid=" + ID
    + rb" seq=([1-9][0-9]{0,3}) tick=([0-9a-f]{8})(?: result=(-1|0|1) last=([0-9a-f]{8}))?\r?$"
)
REQUEST = re.compile(rb"^" + ID + rb": get_message\( flags=([0-9a-f]{8}), get_win=00000000, "
                      rb"get_first=00000000, get_last=ffffffff, hw_id=[0-9a-f]{8}, "
                      rb"wake_mask=[0-9a-f]{8}, changed_mask=[0-9a-f]{8}, internal=00000000 \)$")
REQUEST_HEAD = re.compile(rb"^" + ID + rb": get_message\( ")
REPLY = re.compile(rb"^" + ID + rb": get_message\(\) = ([A-Z0-9_]{1,40}|[0-9a-f]{1,8})(?: \{|$)")
MAX_DELAY = 250_000_000   # arrival ordering bound, not a wire timestamp
MAX_LINE = 8192
MAX_BYTES = 32 << 20


class Project:
    """Keep only bounded numeric IDs and selected fields; never emit input lines."""
    def __init__(self):
        self.owners = {}
        self.active = None
        self.request = None
        self.ambiguous = False
        self.pairs = deque(maxlen=16)
        self.replies = 0
        self.result = None

    def line(self, line, now):
        if self.result is not None:
            return
        if m := INIT.match(line):
            sender, pid, tid = (int(x, 16) for x in m.groups())
            if sender == tid and len(self.owners) < 128:
                self.owners[tid] = pid
            return
        if m := MARK.fullmatch(line):
            kind, pid, tid, seq, tick, rv, dos = m.groups()
            pid, tid, seq, tick = int(pid, 16), int(tid, 16), int(seq), int(tick, 16)
            if kind == b"BEGIN" and rv is None:
                self.active = (pid, tid, seq, tick) if self.owners.get(tid) == pid else None
                self.request = None
                self.ambiguous = False
                self.pairs.clear()
                self.replies = 0
            elif kind == b"END" and rv == b"-1":
                if self.active is None or self.active[:3] != (pid, tid, seq):
                    self.result = ("UNVERIFIED", "fixture PID/TID or call marker not correlated")
                    return
                call_ms = (tick - self.active[3]) & 0xffffffff
                error = int(dos, 16)
                if error == SENTINEL:
                    self.result = ("UNVERIFIED", "GetMessage failed without replacing LastError sentinel")
                    return
                errors = [x for x in self.pairs if x[0] not in DISPATCH_OK]
                if (self.ambiguous or self.request is not None or call_ms > 250 or not self.pairs or len(errors) != 1 or
                    self.replies > len(self.pairs) or errors[0] != self.pairs[-1] or
                    now - errors[0][2] > MAX_DELAY or DOS.get(errors[0][0]) != error):
                    self.result = ("UNVERIFIED", "no unique immediate get_message reply matching LastError")
                    return
                status, flags, reply_at = errors[0]
                self.result = ("CORRELATED", f"pid={pid:08x} tid={tid:08x} call={seq} "
                               f"get_message(flags={flags},win=0,internal=0) -> {status} "
                               f"LastError={error} client_call_ms={call_ms} reply_to_marker_ms={(now-reply_at)/1_000_000:.3f}")
            elif kind == b"END":
                self.active = None
            return
        if self.active is None:
            return
        if m := REQUEST_HEAD.match(line):
            if int(m[1], 16) != self.active[1]:
                return
            if self.request is not None:
                self.ambiguous = True
            full = REQUEST.fullmatch(line)
            flags = full[2].decode("ascii") if full and int(full[2], 16) & 1 else None
            self.request = (flags, now)
        elif m := REPLY.match(line):
            tid, status = int(m[1], 16), m[2].decode("ascii")
            if tid != self.active[1]:
                return
            if self.request is None:
                self.ambiguous = True
                return
            flags, start = self.request
            if flags is not None and now - start <= MAX_DELAY:
                self.pairs.append((status, flags, now))
                self.replies += 1
            elif status not in DISPATCH_OK:
                self.ambiguous = True
            self.request = None


def validate_projection(path, status):
    """Independent artifact-boundary validation; never echo a raw row."""
    if path.is_symlink() or not path.is_file():
        return 2
    with path.open("rb") as selected:
        row = selected.read(513)
    if not row.endswith(b"\n") or row.count(b"\n") != 1 or len(row) > 512:
        return 2
    good = rb"PE_QUEUE_CORRELATED: pid=[0-9a-f]{8} tid=[0-9a-f]{8} call=[1-9][0-9]{0,3} get_message\(flags=[0-9a-f]{8},win=0,internal=0\) -> (?:NO_SUCH_FILE|OBJECT_NAME_NOT_FOUND) LastError=2 client_call_ms=[0-9]{1,3} reply_to_marker_ms=[0-9]{1,3}\.[0-9]{3}\n"
    unavailable = rb"PE_QUEUE_UNVERIFIED: (?:fixture PID/TID or call marker not correlated|GetMessage failed without replacing LastError sentinel|no unique immediate get_message reply matching LastError|private trace exceeded its input budget|no confirmed terminal fixture GetMessage witness|collector input or launch failed|cannot start clean private diagnostic|collector timeout, exit or invalid projection)\n"
    if (status == "0" and re.fullmatch(good,row)) or (status == "2" and re.fullmatch(unavailable,row)):
        sys.stdout.buffer.write(row)
        return 0
    return 2


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--validate-projection":
        return validate_projection(Path(sys.argv[2]), sys.argv[3])
    if (len(sys.argv) != 3 or os.environ.get("GITHUB_ACTIONS") != "true" or
        os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted" or
        not os.environ.get("WINEPREFIX") or not os.environ.get("WAYLAND_DISPLAY")):
        print("PE_QUEUE_UNVERIFIED: requires the existing isolated hosted draft diagnostic")
        return 2
    install, exe = (Path(x).resolve(strict=True) for x in sys.argv[1:])
    with exe.open("rb") as image:
        dos = image.read(64)
        if len(dos) != 64 or not dos.startswith(b"MZ"):
            raise ValueError()
        image.seek(int.from_bytes(dos[60:64], "little"))
        if image.read(6) != b"PE\0\0\x4c\x01":
            raise ValueError()
    env = os.environ.copy()
    for name in ("DISPLAY", "XAUTHORITY", "WAYLAND_SOCKET", "WAYLAND_DEBUG"):
        env.pop(name, None)
    env.update(WINEDEBUG="-all,+server", CASK_WIDTH_QUEUE_SENTINEL="1")
    # No raw file, shell capture or terminal output, even for non-target
    # Wine startup processes. Only the bounded projection below leaves memory.
    p = subprocess.Popen([install / "bin/wine", exe, "--plain-framed-width-probe"],
                         env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE)
    reader = Project()
    deadline = time.monotonic() + 12
    usage, tail, drop = 0, b"", False
    reason = "no confirmed terminal fixture GetMessage witness"
    try:
        with selectors.DefaultSelector() as sel:
            sel.register(p.stderr, selectors.EVENT_READ)
            while time.monotonic() < deadline:
                if not sel.select(timeout=0.15):
                    if p.poll() is not None:
                        break
                    continue
                chunk = os.read(p.stderr.fileno(), 4096)
                if not chunk:
                    break
                usage += len(chunk)
                if usage > MAX_BYTES:
                    reader.result = None
                    reason = "private trace exceeded its input budget"
                    break
                # Chunk framing cannot publish arbitrary lines. Oversized
                # records are dropped as a whole, never matched in fragments.
                for part in chunk.splitlines(keepends=True):
                    if not drop:
                        tail += part
                        if len(tail) > MAX_LINE:
                            tail, drop = b"", True
                    if part.endswith(b"\n"):
                        if not drop:
                            reader.line(tail[:-1], time.monotonic_ns())
                        tail, drop = b"", False
                if reader.result is not None and p.poll() is not None:
                    break
        if reader.result and p.poll() == 2:
            kind, body = reader.result
            print(f"PE_QUEUE_{kind}: {body}", flush=True)
            return 0 if kind == "CORRELATED" else 2
        print(f"PE_QUEUE_UNVERIFIED: {reason}", flush=True)
        return 2
    finally:
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=2)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError):
        # Never include an untrusted exception message or raw trace.
        print("PE_QUEUE_UNVERIFIED: collector input or launch failed", flush=True)
        sys.exit(2)
