"""No absence inference without exact per-ABI fault-path witness."""
import re

PHASE = re.compile(r"PHASE (\w+) tid=([0-9a-f]{4,8}) value=([0-9a-f]{8})$")
# Wine prefix may be optional process ID followed by thread ID.
FAULT = re.compile(r"^(?:[0-9a-f]{4,8}:)?([0-9a-f]{4,8}):warn:seh:\S+ backtrace: --- Exception 0xc0000005(?: at .+)?\.$", re.I)

def scoped_faults(stderr, tid, begin, end):
    lines=stderr.splitlines()
    low=f"{begin} {tid}"; high=f"{end} {tid}"
    if lines.count(low)!=1 or lines.count(high)!=1 or lines.index(low)>=lines.index(high):
        return []
    return [v for v in lines[lines.index(low)+1:lines.index(high)] if (m:=FAULT.fullmatch(v)) and m[1].lower()==tid]

def control(stdout, stderr, rc, abi, mode):
    lines = stdout.splitlines()
    parsed = [PHASE.fullmatch(v) for v in lines]
    if any(m is None for m in parsed):
        return False
    vals = [(m[1], int(m[3], 16)) for m in parsed]
    tids = {m[2].lower() for m in parsed}
    if len(tids) != 1:
        return False
    common = [("bits", abi), ("posted_begin", 0), ("posted_return", 1), ("posted_exact", 0x8049)]
    if mode == "wait":
        return rc == 0 and vals == common + [("wait_begin", 0), ("wait_return", 1), ("timer_exact", 0x113)]
    if mode != "fault" or rc != 0 or vals != common + [("fault_begin", 1), ("fault_return", 0xc0000005)]:
        return False
    # Positive control recorded the deliberately invalid copy-back fault; require same TID.
    return len(scoped_faults(stderr, next(iter(tids)), "CONTROL_BEGIN", "CONTROL_END")) == 1

def observed(stdout, stderr, rc, mapped, abi=32):
    rows = []
    for s in stdout.splitlines():
        f = s.split()
        if len(f) != 8:
            return {"state": "INVALID_OBSERVER_LOG"}
        try:
            rows.append((f[0], *map(int, f[1:])))
        except ValueError:
            return {"state": "INVALID_OBSERVER_LOG"}
    entries = [r for r in rows if r[0] == "entry"]
    first = [r for r in rows if r[0] == "first_result"]
    ready = [r for r in rows if r[0] == "ready"]
    if len(entries)!=1 or len(first)!=1 or len(ready)!=1 or entries[0][6]!=abi or ready[0][6]!=abi or not mapped:
        return {"state": "NO_STARTUP_WITNESS"}
    tid = f"{entries[0][3]:04x}"
    status = first[0][3] & 0xffffffff
    notes = scoped_faults(stderr, tid, "M12_FIRST", "M12_END")
    if status == 0xc0000005:
        return {"state": "FAULT_REPRODUCED" if rc==5 and len(notes)==1 else "FAULT_UNLOCALIZED",
                "tid":tid, "status":f"{status:08x}", "faults":notes}
    if status == 1 and rc == 0 and sum(r[0]=="tick" for r in rows)>=3 and sum(r[0]=="bounded_exit" for r in rows)==1:
        return {"state":"PUMP_ALIVE","tid":tid, "status":f"{status:08x}"}
    return {"state":"OTHER_PUMP_RESULT","tid":tid, "status":f"{status:08x}"}
