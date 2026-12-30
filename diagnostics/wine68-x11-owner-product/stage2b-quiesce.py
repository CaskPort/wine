#!/usr/bin/env python3
"""Bounded independent exact-prefix wineserver quiescence witness (Linux x86-64)."""
import ctypes
import fcntl
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess as sp
import sys
import tempfile
import time

class Unknown(RuntimeError):
    pass

def req(ok,reason):
    if not ok:
        raise Unknown(reason)

class Flock(ctypes.Structure):
    # Linux x86-64 struct flock; validated before use below.
    _fields_=[('l_type',ctypes.c_short),('l_whence',ctypes.c_short),
              ('l_start',ctypes.c_longlong),('l_len',ctypes.c_longlong),
              ('l_pid',ctypes.c_int)]

def lock_owner(fd):
    req(platform.system()=='Linux' and platform.machine()=='x86_64' and
        ctypes.sizeof(Flock)==32 and Flock.l_pid.offset==24,'unsupported flock ABI')
    arg=Flock(fcntl.F_WRLCK,os.SEEK_SET,0,1,0)
    raw=fcntl.fcntl(fd,fcntl.F_GETLK,bytes(arg))
    lock=Flock.from_buffer_copy(raw)
    if lock.l_type==fcntl.F_UNLCK:
        return None
    req(lock.l_type in (fcntl.F_WRLCK,fcntl.F_RDLCK) and lock.l_pid>0,
        'unexpected lock type or owner')
    return lock.l_pid

def canonical_dir(path,uid):
    st=path.lstat()
    req(stat.S_ISDIR(st.st_mode) and st.st_uid==uid and path.resolve()==path,
        'directory not canonical/owned: '+path.name)
    return st

def lock_state(prefix,uid,base=Path('/tmp')):
    try:
        st=canonical_dir(prefix,uid)
    except FileNotFoundError:
        req(not prefix.is_symlink(),'symlinked absent prefix')
        return dict(identity=None,lock='ABSENT_PREFIX',owner=None)
    identity=[st.st_dev,st.st_ino]
    base_dir=base/f'.wine-{uid}'
    server_dir=base_dir/f'server-{st.st_dev:x}-{st.st_ino:x}'
    lock=server_dir/'lock'
    try:
        canonical_dir(base_dir,uid)
        canonical_dir(server_dir,uid)
        initial=lock.lstat()
    except FileNotFoundError:
        return dict(identity=identity,lock='ABSENT_LOCK',owner=None)
    req(stat.S_ISREG(initial.st_mode) and initial.st_uid==uid and not lock.is_symlink(),
        'lock not a canonical owned regular file')
    fd=os.open(lock,os.O_RDWR|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        opened=os.fstat(fd)
        req((opened.st_dev,opened.st_ino)==(initial.st_dev,initial.st_ino),
            'lock changed before observation')
        owner=lock_owner(fd)
        final=lock.lstat()
        req((final.st_dev,final.st_ino)==(opened.st_dev,opened.st_ino),
            'lock changed during observation')
        return dict(identity=identity,lock='HELD' if owner else 'FREE',owner=owner)
    finally:
        os.close(fd)

def proc_identity(proc):
    raw=(proc/'stat').read_text()
    end=raw.rfind(')')
    fields=raw[end+2:].split()
    return fields[0],fields[19]

def process_witness(prefix,install,uid):
    target=b'WINEPREFIX='+os.fsencode(prefix)
    active=[];unknown=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        try:
            if proc.stat().st_uid!=uid:continue
            state,start=proc_identity(proc)
            if state=='Z':continue
            comm=(proc/'comm').read_text().strip()
            try:
                executable=os.readlink(proc/'exe')
            except PermissionError:
                if comm.lower().startswith('wine'):
                    unknown.append(dict(pid=int(proc.name),start=start,reason='Wine-like executable unreadable'))
                continue
            exe=Path(executable.removesuffix(' (deleted)'))
            staged=exe.is_absolute() and exe.is_relative_to(install)
            wine_like=comm.lower().startswith('wine') or exe.name.lower().startswith('wine')
            if not staged and not wine_like:continue
            try:
                raw=(proc/'environ').read_bytes()
            except PermissionError:
                unknown.append(dict(pid=int(proc.name),start=start,reason='Wine-like environment unreadable'))
                continue
            if target not in raw.split(b'\0'):continue
            state2,start2=proc_identity(proc)
            if state2=='Z':continue
            if start2!=start:
                unknown.append(dict(pid=int(proc.name),reason='PID reused during observation'))
                continue
            active.append(dict(pid=int(proc.name),start=start,
                               role='server' if exe.name.startswith('wineserver') else 'client',
                               staged=staged))
        except (FileNotFoundError,ProcessLookupError,NotADirectoryError):
            continue
        except (OSError,ValueError,IndexError):
            unknown.append(dict(pid=int(proc.name),reason='process observation invalid'))
    return dict(active=sorted(active,key=lambda r:r['pid']),
                unknown=sorted(unknown,key=lambda r:r['pid']))

def snapshot(prefix,install,uid):
    lock=lock_state(prefix,uid)
    lock.update(process_witness(prefix,install,uid))
    return lock

def safe_to_signal(state):
    if state['unknown'] or any(not r['staged'] for r in state['active']):
        return False
    if state['lock']=='HELD':
        return any(r['pid']==state['owner'] and r['role']=='server' and r['staged']
                   for r in state['active'])
    return state['lock'] in ('FREE','ABSENT_LOCK','ABSENT_PREFIX')

def tracked_process(pid,start):
    """Independent check of a prior unresolved PID; absence needs actual stat."""
    try:
        state,observed=proc_identity(Path('/proc')/str(pid))
    except (FileNotFoundError,ProcessLookupError,NotADirectoryError):
        return 'EXITED'
    except (OSError,ValueError,IndexError) as exc:
        raise Unknown('tracked process identity unreadable') from exc
    req(observed==start,'tracked PID reused during passive observation')
    return 'EXITED' if state=='Z' else 'LIVE'


def reobserve_before(prefix,install,uid,log,first):
    """Only a known private held owner may wait on transient read errors.

    No signal or cleanup happens here.  Missing from a later aggregate scan
    does not resolve an unknown PID.  Require explicit exit or exact matching
    scoped live identity, and two consecutive fully admitted observations.
    """
    req(first['identity'] is not None and first['lock']=='HELD' and first['unknown'],
        'lock owner or process identity unknown; no signal sent')
    prior={}
    unresolved={}
    exited=set()
    owner_start=None

    def examine(row):
        nonlocal owner_start
        req(row['identity']==first['identity'] and row['lock']=='HELD' and
            row['owner']==first['owner'],'private lock identity changed; no signal sent')
        active={r['pid']:r for r in row['active']}
        unknown={r['pid']:r for r in row['unknown']}
        req(len(active)==len(row['active']) and len(unknown)==len(row['unknown']) and
            not active.keys() & unknown.keys(),'ambiguous PID observation; no signal sent')
        owner=active.get(first['owner'])
        req(owner is not None and owner['role']=='server' and owner['staged'] and
            all(r['staged'] for r in active.values()),
            'private held owner or process scope unproven; no signal sent')
        if owner_start is None:owner_start=owner.get('start')
        req(owner_start is not None and owner.get('start')==owner_start,
            'private lock owner PID identity changed; no signal sent')
        for pid,r in unknown.items():
            req(r.get('reason') in ('Wine-like executable unreadable','Wine-like environment unreadable') and
                isinstance(r.get('start'),str) and re.fullmatch(r'[0-9]+',r['start']) is not None,
                'nontransient or unidentified process; no signal sent')
        for pid,r in (active|unknown).items():
            start=r.get('start','')
            req(isinstance(start,str) and re.fullmatch(r'[0-9]+',start) is not None and prior.get(pid,start)==start,
                'observed PID identity changed; no signal sent')
            prior[pid]=start
        unresolved.update({pid:r['start'] for pid,r in unknown.items()})
        return active,unknown

    examine(first)
    clear=0
    # 25 observations, at most five seconds of passive intervals. No retries
    # for invalid lock/owner, foreign member, PID reuse, or other scan errors.
    deadline=time.monotonic()+5
    for attempt in range(1,26):
        time.sleep(.2)
        row=snapshot(prefix,install,uid)
        record(log,'before-reobserve',dict(observation=attempt,**row))
        active,unknown=examine(row)
        resolved=True
        for pid,start in sorted(unresolved.items()):
            witness=tracked_process(pid,start)
            req(pid not in exited or witness=='EXITED','tracked exited PID reappeared; no signal sent')
            if witness=='EXITED':exited.add(pid)
            if pid in unknown:
                resolution='UNKNOWN'
            elif witness=='EXITED':
                resolution='EXITED' if pid not in active else 'EXIT_RACE'
            elif pid in active and active[pid]['start']==start and active[pid]['staged']:
                resolution='SAME_PRIVATE_LIVE'
            else:
                resolution='UNRESOLVED_LIVE'
            record(log,'before-resolution',dict(pid=pid,start=start,resolution=resolution))
            if resolution not in ('EXITED','SAME_PRIVATE_LIVE'):resolved=False
        clear=clear+1 if resolved and safe_to_signal(row) else 0
        if clear==2:
            record(log,'before-admitted',dict(status='PASSIVE_REOBSERVATION_ADMITTED',
                   observations=attempt,owner=row['owner'],owner_start=owner_start,identity=row['identity']))
            return row
        if time.monotonic()>=deadline:break
    raise Unknown('private process uncertainty persisted; no signal sent')


def quiescent(state,identity):
    return (state['identity']==identity and state['lock'] in ('FREE','ABSENT_LOCK','ABSENT_PREFIX')
            and not state['active'] and not state['unknown'])

def decision(before,kill_rc,wait_rc,after):
    return (safe_to_signal(before) and kill_rc in (0,1) and wait_rc==0 and
            len(after)>=2 and all(quiescent(x,before['identity']) for x in after[-2:]))

def command(server,flag,log):
    with tempfile.TemporaryFile() as output:
        try:
            r=sp.run(['timeout','--kill-after=5s','30s',str(server),flag],
                     stdin=sp.DEVNULL,stdout=output,stderr=sp.STDOUT,timeout=36)
            rc=r.returncode
        except sp.TimeoutExpired:
            rc=124
        size=os.fstat(output.fileno()).st_size
        raw=os.pread(output.fileno(),min(size,8192),max(0,size-8192))
    record(log,'command',dict(flag=flag,rc=rc,output_bytes=size,
                              output_tail=raw.decode(errors='replace')))
    return rc

def exact_runner():
    req(os.environ.get('GITHUB_REPOSITORY')=='CaskPort/wine' and
        os.environ.get('GITHUB_REPOSITORY_ID')=='1389904798' and
        os.environ.get('GITHUB_REF_NAME')=='dot/diag-wine68-x11-owner-product-replay' and
        os.environ.get('GITHUB_EVENT_NAME')=='push' and
        os.environ.get('GITHUB_RUN_ATTEMPT')=='1' and
        os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted','not exact hosted diagnostic context')
    base=Path(os.environ['RUNNER_TEMP'])
    canonical_dir(base,os.getuid())
    return base

def validate_work(work):
    uid=os.getuid();base=exact_runner()
    req(work.name=='probe' and work.parent.parent==base and
        re.fullmatch(r'xorg-(32|64)-fanout',work.parent.name) is not None,
        'not exact Xorg diagnostic work path')
    canonical_dir(work.parent,uid);canonical_dir(work,uid)
    return base

def validate_log(log):
    parent=log.parent
    validate_work(parent)
    req(log.name in ('bootstrap-cleanup.log','cleanup.log') and
        not log.is_symlink(), 'unsafe evidence path')
    if log.exists():
        st=log.lstat();req(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid(),'evidence is not owned regular file')

def record(log,event,data):
    validate_log(log)
    fd=os.open(log,os.O_WRONLY|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    with os.fdopen(fd,'a',encoding='utf-8') as f:
        st=os.fstat(f.fileno());req(stat.S_ISREG(st.st_mode) and st.st_uid==os.getuid(),'evidence changed before append')
        f.write('QUIESCE '+json.dumps(dict(event=event,**data),sort_keys=True)+'\n')

def validate_scope(install,work,prefix,log):
    uid=os.getuid();base=validate_work(work)
    req(prefix==work/'pfx' and prefix==prefix.resolve(strict=False) and
        install==base/'install68' and os.environ.get('WINEPREFIX')==str(prefix),
        'not exact private prefix')
    canonical_dir(install,uid)
    validate_log(log);req(log.parent==work,'evidence does not match work')
    server=install/'bin/wineserver'
    req(server.is_file() and server.resolve().is_relative_to(install),'not staged wineserver')
    marker=work/'unknown-server-state'
    st=marker.lstat()
    req(stat.S_ISREG(st.st_mode) and st.st_uid==uid and not marker.is_symlink() and
        marker.read_text()=='PRIVATE_XORG_WINE_SERVER_SCOPE\n','missing or invalid private unknown-state marker')
    return server,marker

def main(install,work,prefix,log):
    uid=os.getuid()
    server,marker=validate_scope(install,work,prefix,log)
    before=snapshot(prefix,install,uid)
    record(log,'before',before)
    if before['lock']=='ABSENT_PREFIX':
        req(quiescent(before,None),'absent prefix with active or unknown process; no signal sent')
        time.sleep(.2)
        after=snapshot(prefix,install,uid)
        record(log,'after',after)
        req(quiescent(after,None),'absent prefix state changed; no signal sent')
        record(log,'verdict',dict(status='QUIESCED',disposition='NO_PREFIX_NO_SIGNAL',identity=None,observations=2))
        record(log,'state',dict(status='PRIVATE_SERVER_QUIESCED'))
        marker.unlink()
        return 0
    # A held lock must belong to a staged server with exact WINEPREFIX. Never
    # signal a foreign/unknown process. A free/absent lock is also a valid
    # pre-state for the source-defined no-owner return code.
    if before['unknown']:
        before=reobserve_before(prefix,install,uid,log,before)
    req(safe_to_signal(before),'lock owner or process identity unknown; no signal sent')
    kill_rc=command(server,'-k',log)
    wait_rc=command(server,'-w',log)
    deadline=time.monotonic()+5
    after=[]
    while True:
        state=snapshot(prefix,install,uid)
        record(log,'after',dict(observation=len(after)+1,**state))
        after.append(state)
        if decision(before,kill_rc,wait_rc,after) or time.monotonic()>=deadline:
            break
        # Re-observe independently; -w exits zero even on lock-wait error.
        time.sleep(.2)
    req(decision(before,kill_rc,wait_rc,after),'private server termination not independently established')
    record(log,'verdict',dict(status='QUIESCED',kill_rc=kill_rc,wait_rc=wait_rc,
        disposition='KILL_RC1_POST_QUIESCENT' if kill_rc==1 else 'KILL_ACKNOWLEDGED',
        before_lock=before['lock'],after_lock=after[-1]['lock'],
        identity=before['identity'],observations=len(after)))
    # Only the original exact private state marker may now be released.
    record(log,'state',dict(status='PRIVATE_SERVER_QUIESCED'))
    marker.unlink()
    return 0

if __name__=='__main__':
    log=Path(sys.argv[4])
    try:
        sys.exit(main(*(Path(x) for x in sys.argv[1:])))
    except (Unknown,OSError,KeyError,ValueError) as exc:
        try:record(log,'verdict',dict(status='UNKNOWN',reason=str(exc)))
        except (Unknown,OSError,KeyError):print('QUIESCE UNKNOWN: unsafe evidence path',file=sys.stderr)
        sys.exit(1)
