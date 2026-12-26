"""Only actual exec/fork/signal/exit trace records; no PID guessing or raw log upload."""
import json,re,stat,os
from pathlib import Path
CAP=32*1024*1024
TIMED=re.compile(r'^(\d+\.\d+)\s+(.*)$')
EXEC=re.compile(r'^execve\("([^"\\]+)",.*\)\s+=\s+0$')
EXECAT=re.compile(r'^execveat\(AT_FDCWD, \"([^\"\\]+)\",.*\)\s+=\s+0$')
SPAWN=re.compile(r'^(?:clone3?|fork|vfork)\(.*\)\s+=\s+(\d+)$')
EXIT=re.compile(r'^\+\+\+ (?:exited with (\d+)|killed by (SIG[A-Z0-9]+)(?: \(core dumped\))?) \+\+\+$')
SIGNAL=re.compile(r'^--- (SIGSEGV|SIGABRT|SIGTERM|SIGKILL|SIGINT) \{(.*)\} ---$')

def require(ok,msg):
    if not ok:raise RuntimeError(msg)

def read(root,receipt=None):
    files=list(root.glob('trace.*'))
    if receipt is not None:receipt.update(trace_file_count=len(files),trace_bytes=0,event_count=0)
    require(len(files)<=256,'too many traced processes')
    total=0;events=[];unparsed_exec=[];unparsed_count=0
    for p in files:
        require(p.name.split('.')[-1].isdigit() and stat.S_ISREG(p.lstat().st_mode) and not p.is_symlink(),'unsafe trace file')
        total+=p.stat().st_size
        if receipt is not None:receipt.update(trace_bytes=total,event_count=len(events))
        require(total<=CAP,'trace byte cap')
        pid=int(p.name.split('.')[-1]);pending=None
        for line in p.read_text(errors='replace').splitlines():
            m=TIMED.match(line)
            if not m:continue
            t=float(m[1]);body=m[2]
            if body.endswith('<unfinished ...>'):
                pending=(t,body[:-len('<unfinished ...>')]);continue
            if body.startswith('<... ') and ' resumed>' in body:
                if pending is None:continue
                t,first=pending;body=first+body.split(' resumed>',1)[1];pending=None
            if e:=EXEC.match(body) or EXECAT.match(body):events.append((t,pid,'exec',e[1]))
            elif body.startswith(('execve(','execveat(')):
                # Retain only path token/return status, never argv or env.
                unparsed_count+=1
                if len(unparsed_exec)<32:
                    path=re.match(r'^execve(?:at)?\((?:AT_FDCWD, )?\"([^\"]{1,256})\"',body)
                    status=re.search(r'\s+=\s+(-?\d+)(?:\s+([A-Z_]+))?',body)
                    unparsed_exec.append(dict(pid=pid,t=t,path=path[1] if path else None,return_code=status[1] if status else None,errno=status[2] if status else None))
            elif e:=SPAWN.match(body):events.append((t,pid,'spawn',{'child':int(e[1]),'thread':'CLONE_THREAD' in body}))
            elif e:=EXIT.match(body):events.append((t,pid,'exit',int(e[1]) if e[1] is not None else e[2]))
            elif e:=SIGNAL.match(body):
                fields={k:v for k,v in re.findall(r'(si_code|si_pid|si_uid|si_addr)=([^, }]+)',e[2])}
                events.append((t,pid,'signal',dict(signal=e[1],**fields)))
        require(len(events)<=20000,'trace event cap')
    if receipt is not None:receipt.update(trace_file_count=len(files),trace_bytes=total,event_count=len(events),unparsed_exec_count=unparsed_count,unparsed_exec=unparsed_exec)
    return sorted(events,key=lambda e:e[0])

def staged_resolver(install,server):
    install=install.resolve(strict=True);server=server.resolve(strict=True)
    require(server.is_relative_to(install) and server.is_file(),'unsafe staged server')
    def resolve(raw):
        # Wine builds bin_dir relative to the actual DLL directory, so successful
        # execve can contain /lib/wine/../../bin/wineserver despite identical inode.
        # Reject foreign/relative paths before resolving, then authenticate against
        # the existing verified staged binary, not a basename or suffix.
        p=Path(raw)
        if not p.is_absolute() or not p.is_relative_to(install):return None
        if not Path(os.path.normpath(raw)).is_relative_to(install):return None
        try:
            target=p.resolve(strict=True)
            if target.is_relative_to(install) and target.is_file() and target.samefile(server):return str(target)
        except (OSError,RuntimeError):pass
        return None
    return resolve

def diagnostic_receipt(events,resolver,client_pid,observed_server_pids):
    execs=[];related=[];total_exec=0;matched=0;pids=set(observed_server_pids)|{client_pid}
    for t,pid,kind,value in events:
        if kind=='exec':
            total_exec+=1;resolved=resolver(value)
            if resolved:matched+=1;pids.add(pid)
            if resolved or 'wineserver' in value.lower():execs.append(dict(pid=pid,t=t,path=value,verified_server=resolved))
        if kind=='spawn' and value['child'] in pids:pids.add(pid)
    # Selected exec paths only (no arguments/env); preserve first entries even
    # on parser red and any events related to independently observed server PIDs.
    first=[dict(pid=pid,t=t,path=value) for t,pid,kind,value in events if kind=='exec'][:32]
    for t,pid,kind,value in events:
        if pid in pids or (kind=='spawn' and value['child'] in pids):related.append(dict(pid=pid,t=t,event=kind,value=value))
    return dict(total_exec=total_exec,verified_exec_count=matched,server_like_exec=execs[:128],first_exec=first,related_events=related[:256],related_event_count=len(related))

def classify(events,server_paths,client_pid,client_rc,resolver=None):
    if resolver is None:resolver=lambda raw:raw if raw in server_paths else None
    roles={};server_events=[];client_exits=[];server_faults=[];origins=set();terminals={}
    # A server daemon is either the exact staged exec or an inherited child,
    # never merely a process with a similar comm/name. A later exec resets role.
    for t,pid,kind,value in events:
        if kind=='exec':
            if resolved:=resolver(value):
                roles[pid]=pid;origins.add(pid)
                server_events.append(dict(t=t,pid=pid,origin=pid,event='exec',value=value,verified_server=resolved))
            else:roles.pop(pid,None)
        elif kind=='spawn':
            child=value['child']
            require(child>0 and child!=pid,'invalid child PID')
            if pid in roles:
                roles[child]=roles[pid]
                server_events.append(dict(t=t,pid=pid,origin=roles[pid],event='spawn',value=value))
            else:roles.pop(child,None)
        elif kind=='exit':
            if pid==client_pid:client_exits.append(value)
            if pid in roles:
                server_events.append(dict(t=t,pid=pid,origin=roles[pid],event='exit',value=value))
                terminals.setdefault(pid,[]).append((t,value));roles.pop(pid,None)
        elif kind=='signal' and pid in roles:
            server_events.append(dict(t=t,pid=pid,origin=roles[pid],event='signal',value=value))
            if value['signal']=='SIGSEGV':server_faults.append(dict(t=t,pid=pid,origin=roles[pid],**value))
    require(len(server_events)<=1024,'server trace result cap')
    require(client_exits==[client_rc],'direct Wine client terminal trace/receipt mismatch')
    require(origins,'no staged server exec trace')
    faults=[]
    for row in server_faults:
        terminal=[v for t,v in terminals.get(row['pid'],[]) if t>=row['t']]
        if len(terminal)==1 and terminal[0] in ('SIGSEGV','SIGABRT'):
            faults.append(dict(row,terminal=terminal[0],kernel_fault=row.get('si_code') in ('SEGV_MAPERR','SEGV_ACCERR','SEGV_BNDERR','SEGV_PKUERR','SI_KERNEL')))
    return dict(direct_client_exit=client_rc,direct_client_pid=client_pid,server_origins=sorted(origins),events=server_events,
                faults=faults,status='SERVER_FAULT_WITH_TERMINAL_SIGNAL' if any(r['kernel_fault'] for r in faults) else 'SERVER_FAULT_NOT_PROVEN')

def owner_matches(parsed,observations):
    matches=[]
    for fault in parsed['faults']:
        if not fault['kernel_fault']:continue
        pid=fault['pid']
        # Match the independently observed process incarnation inside its
        # traced birth/fault interval; do not accept reused PID after fault.
        births=[e['t'] for e in parsed['events'] if e['origin']==fault['origin'] and (
            (e['event']=='exec' and e['pid']==pid) or
            (e['event']=='spawn' and e['value']['child']==pid))]
        if len(births)!=1:continue
        candidates=[]
        for obs in observations:
            if not births[0]<=obs.get('wall_epoch',-1)<=fault['t']:continue
            for srv in obs.get('servers',[]):
                if obs.get('lock')=='HELD' and obs.get('owner')==pid==srv['pid'] and srv['staged'] and srv['start']:
                    candidates.append(dict(pid=pid,start=srv['start'],elapsed=obs['elapsed'],wall_epoch=obs['wall_epoch']))
        if len({r['start'] for r in candidates})==1:matches+=candidates
    return matches
