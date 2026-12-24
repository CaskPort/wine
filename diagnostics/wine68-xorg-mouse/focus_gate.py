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


DESC = re.compile(r"WINE_X11_WINDOW (\d+) override ([01]) viewable ([01]) parent (\d+) input_hint (-1|0|1) take_focus ([01]) active (\d+) focus (\d+) within ([01])")


def direct_wine_focus(window, invoke, describe, record, *, clock=time.monotonic,
                      sleep=time.sleep, timeout=10.0):
    """Wine foreground setup uses actual X focus, not the FVWM active hint.

    Wine's WM_TAKE_FOCUS client can fail EWMH activation under this fixture.
    Require the real X focus relationship and xdotool top-level witness twice;
    the independent Win32 observer must still establish GetForegroundWindow.
    """
    target=str(int(window))

    def inspect():
        text=describe()
        record(text)
        m=DESC.fullmatch(text)
        if not m or m[1]!=target or m[3]!="1":
            raise RuntimeError("Wine window description missing/invalid")
        return m

    inspect()
    activation=invoke("windowfocus","--sync",target)
    if activation.returncode:
        raise RuntimeError(f"direct Wine windowfocus: exit {activation.returncode}")
    deadline=clock()+timeout
    stable=0
    while clock()<deadline:
        r=invoke("getwindowfocus")
        if r.returncode:
            raise RuntimeError(f"getwindowfocus: exit {r.returncode}")
        actual=r.stdout.strip()
        if not re.fullmatch(r"[1-9][0-9]*",actual):
            raise RuntimeError("getwindowfocus: malformed window ID")
        desc=inspect()
        if actual==target and desc[9]=="1":
            stable+=1
            if stable==2:
                record(f"WINE_DIRECT_X_FOCUS_STABLE {target}")
                return
        else:stable=0
        sleep(0.15)
    raise RuntimeError(f"Wine direct X focus did not stabilize for {target}")


HIT = re.compile(r"NATIVE_HIT (\d+) (-?\d+) (-?\d+) (\d+) (\d+) focus (\d+) active (\d+) root-child (\d+)")

def hover_away(hit, target, away, coords):
    """Require real pointer target, but unchanged native focus and activation."""
    m=HIT.fullmatch(hit)
    if not m or int(m[1])!=int(target) or int(m[6])!=int(away) or int(m[7])!=int(away):
        raise RuntimeError("hover unexpectedly activated target or missed target: "+hit)
    if int(m[8])<=0 or (int(m[4]),int(m[5]))!=coords or int(target)==int(away):
        raise RuntimeError("invalid hover geometry/identity: "+hit)
    return m

def click_preflight(log):
    """Native receiver—not XSendEvent—must observe exactly one left pair in focus."""
    edges=re.findall(r"(?m)^NATIVE_BUTTON (\d+) (down|up) (\d+) (\d+)$",log)
    if edges!=[("1","down","0","1"),("1","up","0","1")]:
        raise RuntimeError("native click-to-focus preflight lost/duplicated edge: "+str(edges))
    if len(re.findall(r"(?m)^NATIVE_BUTTON ",log))!=2:
        raise RuntimeError("malformed extra native edge")
