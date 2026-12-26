#!/usr/bin/env python3
"""Bounded independent exact-prefix wineserver quiescence witness (Linux x86-64)."""
import ctypes
import fcntl
import json
import os
from pathlib import Path
import platform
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

def proc_tracer_pid(proc):
    lines=(proc/'status').read_text().splitlines()
    tracer=[int(l.split(':',1)[1].strip()) for l in lines if l.startswith('TracerPid:')]
    req(len(tracer)==1 and tracer[0]>=0,'missing tracer identity')
    return tracer[0]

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
                    unknown.append(dict(pid=int(proc.name),reason='Wine-like executable unreadable'))
                continue
            exe=Path(executable.removesuffix(' (deleted)'))
            staged=exe.is_absolute() and exe.is_relative_to(install)
            wine_like=comm.lower().startswith('wine') or exe.name.lower().startswith('wine')
            if not staged and not wine_like:continue
            try:
                raw=(proc/'environ').read_bytes()
            except PermissionError:
                unknown.append(dict(pid=int(proc.name),reason='Wine-like environment unreadable'))
                continue
            if target not in raw.split(b'\0'):continue
            role='server' if exe.name.startswith('wineserver') else 'client'
            tracer_pid=None
            if role=='server' and staged:
                tracer_pid=proc_tracer_pid(proc)
            state2,start2=proc_identity(proc)
            if state2=='Z':continue
            if start2!=start:
                unknown.append(dict(pid=int(proc.name),reason='PID reused during observation'))
                continue
            active.append(dict(pid=int(proc.name),start=start,
                               role=role,staged=staged,tracer_pid=tracer_pid))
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

def quiescent(state,identity):
    return (state['identity']==identity and state['lock'] in ('FREE','ABSENT_LOCK','ABSENT_PREFIX')
            and not state['active'] and not state['unknown'])

def decision(before,kill_rc,wait_rc,after):
    return (safe_to_signal(before) and kill_rc in (0,1) and wait_rc==0 and
            len(after)>=2 and all(quiescent(x,before['identity']) for x in after[-2:]))

