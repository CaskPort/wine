from focus_gate import managed_focus, ACTIVE_MISSING, ACTIVE_REPORT
from subprocess import CompletedProcess,CalledProcessError

def ok(value=""):
    return CompletedProcess([],0,value,"")

def absent():
    return CompletedProcess([],1,"",ACTIVE_MISSING+"\n"+ACTIVE_REPORT+"\n")

def exercise(active,focus,expected,*,activation=None,timeout=1.2):
    # Independent fake X command responses and monotonic clock. Activation
    # must not be mistaken for actual focus; no real X server in this test.
    t=0.0;events=[];calls=[]
    queues={"getactivewindow":list(active),"getwindowfocus":list(focus)}
    def invoke(*args):
        calls.append(args)
        if args[0]=='windowactivate':
            assert args==('windowactivate','42')
            return activation if activation is not None else ok()
        q=queues[args[0]]
        return q.pop(0) if len(q)>1 else q[0]
    def sleep(dt):
        nonlocal t;t+=dt
    try:
        managed_focus("42",invoke,events.append,clock=lambda:t,sleep=sleep,timeout=timeout)
    except RuntimeError:
        assert not expected,events
    else:assert expected,events
    if expected:
        assert events[-1].startswith("MANAGED_FOCUS_STABLE 42 ")
        assert sum(x=="FOCUS_POLL 42 active 42 focus 42" for x in events)>=2
    else:assert not any(x.startswith("MANAGED_FOCUS_STABLE") for x in events)
    return events,calls

# Exact previously observed temporary property error fails the old check_output
# path immediately, but now requires two real matching IDs after recovery.
r=absent()
try:r.check_returncode()
except CalledProcessError:pass
else:raise AssertionError("prior red control did not fail")
events,_=exercise([absent(),ok("42"),ok("42")],[ok("42")],True)
assert "ACTIVE_PROPERTY_TRANSIENT_MISSING" in events
exercise([ok("42")],[ok("42")],True)
# One correct poll then missing/wrong must reset stability.
exercise([ok("42"),absent(),ok("42"),ok("42")],[ok("42")],True)
events,calls=exercise([absent()],[ok("42")],False)
assert events[-1].startswith("MANAGED_FOCUS_TIMEOUT") and sum(x[0]=='windowactivate' for x in calls)==2
exercise([ok("99")],[ok("42")],False)
exercise([ok("42")],[ok("99")],False)
exercise([ok("42"),ok("99")],[ok("42")],False)
exercise([CompletedProcess([],1,"","unrelated X server error")],[ok("42")],False)
exercise([ok("42"),ok("42")],[CompletedProcess([],1,"","unexpected focus error")],False)
exercise([ok("42\n99")],[ok("42")],False)
exercise([ok("42")],[ok("42")],False,activation=CompletedProcess([],1,"","activation failed"))
print("MANAGED_FOCUS_SELFTEST_PASS 3 positive 8 negative + old red")
