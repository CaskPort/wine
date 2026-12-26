"""Separate observed no-request release from an instrumented idle timer exit."""
import re
import passive

def req(ok,msg):
    if not ok:raise ValueError(msg)

def stable_hives(samples):
    return len(samples)>=2 and passive.valid(samples[-2]['hives']) and samples[-2]['hives']==samples[-1]['hives']

def verdict(lane,owner,samples,boot_rc,fg_pid=None,fg_rc=None,fg_log=b''):
    req(lane in ('ordinary','foreground_idle45') and owner and owner['tracer_pid']==0,'invalid lane/owner')
    req(samples and len(samples)<=501,'sample count')
    req(boot_rc==0,'boot did not succeed')
    free_seen=False
    elapsed=-1
    for sample in samples:
        req(sample['elapsed']>=elapsed,'time reversed')
        elapsed=sample['elapsed']
        if sample['crash']:return 'SOURCE_SIGSEGV_MESSAGE_OBSERVED'
        s=sample['process']
        if passive.held_identity(s)==owner:
            if free_seen: return 'OWNER_NOT_PROVEN'
        elif passive.free(s,owner):free_seen=True
        else:return 'OWNER_NOT_PROVEN'
    if len(samples)>=2 and all(passive.free(x['process'],owner) for x in samples[-2:]):
        if not stable_hives(samples):return 'RELEASED_HIVES_MISSING_OR_UNSTABLE'
        if lane=='ordinary':
            req(fg_pid is None and fg_rc is None and not fg_log,'ordinary lane altered')
            return 'NO_REQUEST_RELEASE_VALID_HIVES_EXIT_CODE_UNKNOWN'
        req(owner['pid']==fg_pid,'foreground PID not lock owner')
        if fg_rc is None:return 'FOREGROUND_EXIT_STATUS_MISSING'
        if fg_rc!=0:return 'FOREGROUND_NONZERO_EXIT'
        text=fg_log.decode('utf-8',errors='strict')
        starts=re.findall(r'^wineserver: starting \(pid=(\d+)\)$',text,re.M)
        ends=re.findall(r'^wineserver: exiting \(pid=(\d+)\)$',text,re.M)
        shutdown=list(re.finditer(r'^wineserver: shutting down$',text,re.M))
        if starts!=[str(fg_pid)] or ends!=[str(fg_pid)] or len(shutdown)!=1:return 'FOREGROUND_IDLE_TRACE_INCOMPLETE'
        if not (text.index('wineserver: starting') < shutdown[0].start() < text.index('wineserver: exiting')):return 'FOREGROUND_IDLE_TRACE_INCOMPLETE'
        return 'FOREGROUND_IDLE45_EXIT0_VALID_HIVES'
    if free_seen:return 'RELEASE_NOT_STABLE'
    if lane=='foreground_idle45' and fg_rc is not None:return 'FOREGROUND_EXIT_OWNER_MISMATCH'
    return 'HELD_VALID_AT_BOUND' if stable_hives(samples) else 'HELD_HIVES_MISSING_AT_BOUND'
