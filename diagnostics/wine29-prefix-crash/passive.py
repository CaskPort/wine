#!/usr/bin/env python3
"""Pure passive wait and durable hive observation; no Wine client or signal here."""
import hashlib,json,os,stat,time
from pathlib import Path
import history
HIVES=history.HIVES
BOUND=55.0
POLL=.2


def req(ok,msg):
    if not ok:raise RuntimeError(msg)


def durable_hives(prefix):
    if prefix.exists() or prefix.is_symlink():req(prefix.is_dir() and not prefix.is_symlink() and prefix.resolve()==prefix,'unsafe prefix root')
    rows={}
    for name in HIVES:
        p=prefix/name
        try:fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        except FileNotFoundError:rows[name]={'present':False};continue
        try:
            first=os.fstat(fd)
            req(stat.S_ISREG(first.st_mode) and first.st_nlink==1 and first.st_size<=32_000_000,'unsafe hive '+name)
            with os.fdopen(fd,'rb',closefd=False) as f:raw=f.read(32_000_001)
            second=os.fstat(fd)
            try:current=p.lstat()
            except FileNotFoundError:rows[name]={'present':False};continue
            req(not stat.S_ISLNK(current.st_mode) and p.resolve()==p,'unsafe current hive '+name)
            identity=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns)
            stable=identity(first)==identity(second)==identity(current) and len(raw)==first.st_size
            req(len(raw)<=32_000_000,'hive cap')
            rows[name]=dict(present=True,stable=stable,header=raw.startswith(b'WINE REGISTRY Version 2\n'),
                            win64=b'#arch=win64' in raw.splitlines(),size=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        finally:os.close(fd)
    return rows


def valid(rows):
    return all(rows[n].get('present') and rows[n].get('stable') and rows[n].get('header') and rows[n].get('win64') and rows[n].get('size',0)>0 for n in HIVES)


def held_identity(s):
    if s.get('lock')!='HELD' or s.get('unknown') or s.get('observation_error'):return None
    owners=[r for r in s.get('servers',[]) if r['pid']==s.get('owner') and r['staged'] and r['tracer_pid']==0]
    if len(owners)!=1 or not owners[0]['start'] or not s.get('identity'):return None
    return dict(pid=owners[0]['pid'],start=owners[0]['start'],prefix=s['identity'],tracer_pid=0)


def free(s,identity):
    return s.get('identity')==identity['prefix'] and s.get('lock') in ('FREE','ABSENT_LOCK') and not s.get('clients') and not s.get('servers') and not s.get('unknown') and not s.get('observation_error')


def initial_owner(observations):
    known=[(i,held_identity(o),o['elapsed']) for i,o in enumerate(observations) if held_identity(o) is not None]
    req(known,'no independent untraced boot server lock witness')
    first,identity,elapsed=known[0]
    req(all(row==identity for _,row,_ in known),'server identity changed during boot')
    terminal_free=False
    for obs in observations[first:]:
        if held_identity(obs)==identity:
            req(not terminal_free,'server identity changed after free during boot')
        elif free(obs,identity):terminal_free=True
        else:raise RuntimeError('boot owner continuity not proven')
    return identity,elapsed


def observe(report,start,receipt_at,read_state,read_hives,read_crash,save,clock=time.monotonic,sleep=time.sleep,seconds=BOUND):
    req(0<seconds<=BOUND,'bad passive bound')
    result=dict(status='NOT_PROVEN',bound_seconds=seconds,samples=[])
    report['passive']=result;save()
    if read_crash():
        result['status']='SOURCE_SIGSEGV_MESSAGE_OBSERVED';save();return result['status']
    try:identity,first_lock=initial_owner(report['observations'])
    except RuntimeError as e:
        result['status']='SERVER_IDENTITY_CHANGED' if 'changed' in str(e) else 'OWNER_NOT_PROVEN'
        result['initial_owner_failure']=str(e);save();return result['status']
    result.update(boot_owner=identity,first_lock_elapsed=first_lock)
    deadline=receipt_at+seconds;previous_valid=None;previous_free=None
    while True:
        when=clock();state=read_state();hives=read_hives();crash=read_crash()
        sample=dict(elapsed=round(when-start,3),after_direct=round(when-receipt_at,3),after_first_lock=round(when-start-first_lock,3),
                    process=state,hives=hives,source_sigsegv_message=crash,valid=valid(hives),finished_elapsed=round(clock()-start,3))
        req(len(result['samples'])<400,'passive sample cap')
        result['samples'].append(sample);save()
        # Crash signature must remain a separate actual observed fact.
        if crash:
            result['status']='SOURCE_SIGSEGV_MESSAGE_OBSERVED';break
        owner=held_identity(state)
        if owner is not None and owner!=identity:
            result['status']='SERVER_IDENTITY_CHANGED';break
        if state.get('observation_error') or state.get('unknown') or (owner is None and not free(state,identity)):
            result['status']='OWNER_NOT_PROVEN';break
        if owner==identity and previous_free is not None:
            result['status']='OWNER_NOT_PROVEN';break
        if owner==identity and valid(hives):
            # Require two independent stable identical snapshots while exact
            # original owner still holds lock and remains untraced.
            if previous_valid is not None and hives==previous_valid['hives']:
                result['first_valid']=previous_valid
                result['status']='VALID_HIVES_WHILE_HELD';break
            previous_valid=sample
        else:previous_valid=None
        if free(state,identity):
            if previous_free is not None and hives==previous_free['hives']:
                result['status']='NATURAL_FREE_VALID_HIVES' if valid(hives) else 'NATURAL_FREE_HIVES_MISSING_OR_INVALID';break
            previous_free=sample
        else:previous_free=None
        if when>=deadline:
            result['status']='PASSIVE_TIMEOUT';break
        sleep(min(POLL,max(0,deadline-clock())))
    result['final']=sample;save()
    return result['status']
