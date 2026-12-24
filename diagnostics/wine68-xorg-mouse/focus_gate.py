"""Bounded EWMH activation witness; no fallback to raw XSetInputFocus."""
import re
import subprocess
import time

# xdotool 3.20160805.1 emits this when the WM clears the EWMH property
# during a transition. Only this specific observed read failure is retryable.
ACTIVE_MISSING = "XGetWindowProperty[_NET_ACTIVE_WINDOW] failed (code=1)"
ACTIVE_REPORT = "xdo_get_active_window reported an error"


def managed_focus(window, invoke, record, *, clock=time.monotonic,
                  sleep=time.sleep, timeout=20.0):
    """Issue normal EWMH activation and require stable actual active+focus IDs.

    invoke(*args) must use bounded subprocess execution and return a
    CompletedProcess-like value. No input is injected here.
    """
    target=str(int(window))
    deadline=clock()+timeout
    next_activation=-1.0
    stable=0
    attempts=0

    def query(name):
        r=invoke(name)
        if r.returncode==0:
            value=r.stdout.strip()
            if not re.fullmatch(r"[1-9][0-9]*",value):
                raise RuntimeError(f"{name}: malformed window ID")
            return value
        if (name=="getactivewindow" and r.returncode==1 and
                ACTIVE_MISSING in r.stderr and ACTIVE_REPORT in r.stderr):
            record("ACTIVE_PROPERTY_TRANSIENT_MISSING")
            return None
        # Do not convert unexpected X errors or other command failure to
        # successful observation. They are explicit setup errors.
        raise RuntimeError(f"{name}: unexpected exit {r.returncode}")

    while clock()<deadline:
        if clock()>=next_activation:
            r=invoke("windowactivate",target)
            attempts+=1
            record(f"ACTIVATE_REQUEST {target} rc {r.returncode}")
            if r.returncode:
                # Activation request failures aren't a valid transition.
                raise RuntimeError(f"windowactivate: exit {r.returncode}")
            next_activation=clock()+1.0
        active=query("getactivewindow")
        # Always independently observe focus, even if active temporarily
        # missing, so the evidence separates the two states.
        focus=query("getwindowfocus")
        record(f"FOCUS_POLL {target} active {active or 'none'} focus {focus}")
        if active==focus==target:
            stable+=1
            if stable==2:
                record(f"MANAGED_FOCUS_STABLE {target} attempts {attempts}")
                return
        else:
            stable=0
        sleep(0.15)
    record(f"MANAGED_FOCUS_TIMEOUT {target} attempts {attempts}")
    raise RuntimeError(f"managed focus did not stabilize for window {target}")
