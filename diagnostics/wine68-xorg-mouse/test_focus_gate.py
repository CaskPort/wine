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

from focus_gate import direct_wine_focus
def dex(focus,desc,expected,activation=None):
    now=0.0;events=[];calls=[];q=list(focus);v=list(desc)
    def call(*args):
        calls.append(args)
        if args[0]=='windowfocus':
            assert args==('windowfocus','--sync','42')
            return activation if activation is not None else ok()
        assert args==('getwindowfocus',)
        return q.pop(0) if len(q)>1 else q[0]
    def describe():return v.pop(0) if len(v)>1 else v[0]
    def sleep(dt):
        nonlocal now;now+=dt
    try:direct_wine_focus("42",call,describe,events.append,clock=lambda:now,sleep=sleep,timeout=.7)
    except RuntimeError:assert not expected,events
    else:assert expected,events
    assert any(x=="WINE_DIRECT_X_FOCUS_STABLE 42" for x in events)==expected

def desc(active=0,focus=42,within=1,w=42):
    return f"WINE_X11_WINDOW {w} override 0 viewable 1 parent 100 input_hint 0 take_focus 1 active {active} focus {focus} within {within}"
# Exact active-window-none / actual top-level focus proof, independent of EWMH.
dex([ok("42")],[desc(focus=2097478,within=0),desc(),desc()],True)
# A legitimate Wine-owned child can be the X input focus; xdotool still maps
# it to the top-level and independent XQueryTree must attest membership.
dex([ok("42")],[desc(focus=43,within=1,active=99)],True)
dex([ok("99")],[desc()],False)
dex([ok("42")],[desc(focus=99,within=0)],False)
dex([ok("42")],[desc(w=99)],False)
dex([ok("42")],["malformed"],False)
dex([ok("42")],[desc()],False,activation=CompletedProcess([],1,"","failed"))
print("DIRECT_WINE_X_FOCUS_SELFTEST_PASS 2 positive 5 negative")


from focus_gate import hover_away,click_preflight
hit="NATIVE_HIT 42 190 230 150 150 focus 99 active 99 root-child 777"
hover_away(hit,42,99,(150,150))
for bad in (hit.replace("focus 99","focus 42"),hit.replace("active 99","active 42"),
            hit.replace("NATIVE_HIT 42","NATIVE_HIT 43"),hit.replace("150 150","140 150"),
            hit.replace("root-child 777","root-child 0"),""):
    try:hover_away(bad,42,99,(150,150))
    except RuntimeError:pass
    else:raise AssertionError("hover accepted: "+bad)
edges="NATIVE_BUTTON 1 down 0 1\nNATIVE_BUTTON 1 up 0 1\n"
click_preflight(edges)
for bad in (edges.replace("down 0","down 1"),edges.replace("up 0 1","up 0 0"),
            edges.splitlines()[0],edges+edges,edges+"NATIVE_BUTTON malformed\n"):
    try:click_preflight(bad)
    except RuntimeError:pass
    else:raise AssertionError("invalid edges accepted")
print("CLICK_FOCUS_PREFLIGHT_SELFTEST_PASS 2 positive 11 negative")
