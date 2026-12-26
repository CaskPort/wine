#!/usr/bin/env python3
"""One passive native-i386 registry timer witness; no RegFlushKey in probe."""
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import time

import archive
import replay

MARKER = b'\"Marker\"=\"native-i386-timer-51953599491\"'
TRACE = re.compile(r'^\s*(\d+\.\d{3}):([0-9a-fA-F]+):([0-9a-fA-F]+):'
                   r'(trace|err|warn|fixme):([^:]+):([^ ]+) (.*)$')
CAP = 64 * 1024 * 1024

def events(lines):
    entries, roots, returns, flushes, errors = [], [], {}, [], []
    pending = {}
    for line in lines:
        if not any(s in line for s in ('DriverEntry','NtOpenKeyEx','NtFlushKey',
                                        'Failed opening root registry key','Failed flushing registry')):
            continue
        m = TRACE.match(line.rstrip())
        if not m:
            continue
        ticks,pid,tid,level,channel,fn,body = m.groups()
        row=dict(t=float(ticks),pid=pid,tid=tid,line=line.rstrip()[:2048])
        who=(pid,tid)
        if level=='err' and channel=='mountmgr' and 'registry' in body:
            errors.append(row)
        if channel=='mountmgr' and fn=='DriverEntry':
            entries.append(row)
        if channel=='reg' and fn=='NtOpenKeyEx':
            if 'MAXIMUM_ALLOWED' in body or ',2000000,' in body.lower():
                if 'L"Registry"' in body.replace('\\',''):
                    roots.append(row)
                    pending[who]=row
                    continue
            if who in pending:
                ret=re.fullmatch(r'<-\s+(?:0x)?([0-9a-fA-F]+)',body)
                if ret:
                    returns[who]=(pending.pop(who),int(ret.group(1),16))
                else:
                    pending.pop(who,None)
        if channel=='reg' and fn=='NtFlushKey':
            handle=re.fullmatch(r'key=(?:0x)?([0-9a-fA-F]+)',body)
            if handle:
                flushes.append((row,int(handle.group(1),16)))
    matches=[]
    for flush,handle in flushes:
        who=(flush['pid'],flush['tid'])
        if who not in returns:continue
        root,h=returns[who]
        same=[d for d in entries if d['pid']==flush['pid'] and d['t']<=root['t']]
        if h == 0 or h!=handle or not same:continue
        driver=max(same,key=lambda d:d['t'])
        elapsed=round(flush['t']-root['t'],3)
        if elapsed >= 29.5:
            matches.append(dict(driver=driver,root=root,flush=flush,
                                from_root_seconds=elapsed,
                                from_driver_seconds=round(flush['t']-driver['t'],3)))
    return dict(entries=entries,roots=roots,root_returns=len(returns),
                flushes=[r for r,h in flushes],errors=errors,matches=matches)

def process_rows(prefix, stage):
    rows=[]
    target=b'WINEPREFIX='+os.fsencode(prefix)
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():continue
        try:
            if target not in (proc/'environ').read_bytes().split(b'\0'):continue
            exe=(proc/'exe').resolve(strict=True)
            if not exe.is_relative_to(stage):continue
            raw=(proc/'stat').read_text()
            end=raw.rfind(')')
            fields=raw[end+2:].split()
            if fields[0]=='Z':continue
            argv=(proc/'cmdline').read_bytes().split(b'\0')
            # Capture only process name, not arguments.
            name=os.fsdecode(argv[0])[:192]
            rows.append(dict(pid=int(proc.name),start=fields[19],exe=str(exe),
                             process=name,threads=len(list((proc/'task').iterdir()))))
        except (OSError,ValueError,IndexError):pass
    return sorted(rows,key=lambda r:r['pid'])

def witness(summary, user_hive):
    return replay.valid_hives(summary) and MARKER in user_hive.splitlines()

def same_server(before, after, waiter_pid):
    def servers(rows):
        return {(r['pid'],r['start']) for r in rows if
                Path(r['exe']).name.startswith('wineserver') and r['pid'] != waiter_pid}
    return bool(servers(before) & servers(after))

def current(prefix):
    out={}
    for name in replay.HIVES:
        p=prefix/name
        if not p.exists():
            out[name]={'present':False};continue
        replay.req(p.is_file() and not p.is_symlink() and p.resolve()==p and
                   0 < p.stat().st_size <= 32_000_000,'unsafe hive')
        with p.open('rb') as f:
            head=f.read(512)
        out[name]=dict(present=True,header=head.startswith(b'WINE REGISTRY Version 2\n'),
                       arch=b'#arch=win32' in head.splitlines())
    # Read user.reg only after all files appear.
    return out, (prefix/'user.reg').read_bytes() if replay.valid_hives(out) else b''

def check_prior(work, evidence):
    aid=17914661565
    api=f'repos/CaskPort/wine/actions/artifacts/{aid}'
    meta=json.loads(sp.check_output(['gh','api',api]))
    wf=meta['workflow_run']
    digest='39111431f8a0c99cc5572c73a0ae60af5e6900ae75e184a27d088923e4095158'
    replay.req(meta['id']==aid and not meta['expired'] and meta['size_in_bytes']==450629 and
               meta['digest']=='sha256:'+digest and wf['id']==51953599491 and
               wf['head_sha']=='509a5549f98dfbe36bf8d6dc8e2542fd7bff4278' and
               wf['repository_id']==wf['head_repository_id']==1389904798, 'prior provenance')
    path=work/'prior.zip'
    with path.open('xb') as f:sp.run(['gh','api',api+'/zip'],stdout=f,check=True,timeout=120)
    replay.req(path.stat().st_size==450629 and archive.sha(path)==digest,'prior seal')
    import zipfile
    with zipfile.ZipFile(path) as z:
        for file in ('unflushed/result.json','unflushed/immediate.json',
                     'unflushed/after-natural-wait.json','explicit-flush/result.json'):
            replay.req(z.namelist().count(file)==1 and z.getinfo(file).file_size<4096,'prior receipt')
            raw=z.read(file)
            (evidence/('prior-'+file.replace('/','-'))).write_bytes(raw)
        fail=json.loads(z.read('unflushed/result.json'))
        replay.req(fail['natural_exit']=='WAIT_TIMEOUT' and
                   fail['after_natural_wait']=='HIVES_INVALID_OR_ABSENT','prior is not red')

def main(work, evidence, marker):
    replay.req(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted','hosted only')
    work.mkdir(mode=0o700);evidence.mkdir(mode=0o700)
    replay.pe32(marker)
    check_prior(work,evidence)
    dest=replay.prepare(work,evidence)
    stage=dest/'stage/usr';wine=stage/'bin/wine';server=stage/'bin/wineserver'
    prefix=dest/'timer-prefix';home=dest/'timer-home';home.mkdir(mode=0o700)
    replay.req(not prefix.exists() and not list(stage.rglob('x86_64-unix')),'not isolated native')
    env={k:v for k,v in os.environ.items() if k in ('DISPLAY','XAUTHORITY')}
    replay.req(env.get('DISPLAY','').startswith(':') and Path(env['XAUTHORITY']).is_file(),
               'private X display required')
    env.update(HOME=str(home),PATH='/usr/bin:/bin',LC_ALL='C',WINEARCH='win32',
               WINEPREFIX=str(prefix),WINELOADER=str(wine),WINESERVER=str(server),
               WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d',
               WINEDEBUG='-all,+timestamp,+pid,+reg,+mountmgr,+wineboot')
    report=dict(status='NOT_RUN',observations=[])
    clock=time.monotonic
    start=clock(); waiter=None
    def observe(label):
        hives,raw=current(prefix)
        row=dict(label=label,elapsed_seconds=round(clock()-start,3),hives=hives,
                 marker=witness(hives,raw),processes=process_rows(prefix,stage),
                 wait_rc=waiter.poll() if waiter is not None else None)
        report['observations'].append(row)
        return row
    trace=work/'passive.trace'
    try:
        with trace.open('xb') as output:
            # Persist the output FD: descendants continue to log after wineboot
            # exits, unlike the earlier unlinked temporary capture.
            sp.run([wine,'wineboot.exe','-i'],env=env,stdin=sp.DEVNULL,
                   stdout=output,stderr=sp.STDOUT,check=True,timeout=80)
            report['boot']='EXIT_0'
            immediate=observe('boot-return')
            replay.req(immediate['hives']['system.reg']['present'] is False,
                       'did not reproduce missing system.reg')
            ret=sp.run([wine,marker],env=env,stdout=sp.PIPE,stderr=output,
                       stdin=sp.DEVNULL,check=True,timeout=20)
            replay.req(ret.stdout.strip()==b'MARKER_SET_AND_READBACK_NO_FLUSH','marker receipt')
            marker_row=observe('marker-return')
            waiter=sp.Popen([server,'-w'],env=env,stdin=sp.DEVNULL,
                            stdout=output,stderr=sp.STDOUT)
            deadline=clock()+55
            last_hives=None
            while True:
                replay.req(trace.stat().st_size<=CAP,'trace cap exceeded')
                hives,raw=current(prefix)
                state=(tuple((n,hives[n].get('present')) for n in replay.HIVES),
                       waiter.poll(),witness(hives,raw))
                if state!=last_hives:
                    observe('state-transition')
                    last_hives=state
                if state[-1] or clock()>=deadline:
                    break
                # Poll the publication condition, not a fixed sleep followed
                # by an assumed success. Do not introduce another Wine client.
                time.sleep(.2)
            final=observe('before-any-cleanup')
            replay.snapshot(prefix,evidence,'passive-before-cleanup')
            with trace.open(errors='replace') as f:
                parsed=events(f)
            # Only selected trace rows are retained; avoid publishing the
            # complete high-volume registry trace.
            (evidence/'timer-trace-events.json').write_text(json.dumps(parsed,sort_keys=True))
            report['trace_matches']=len(parsed['matches'])
            report['same_server']=same_server(marker_row['processes'],final['processes'],waiter.pid)
            report['status']='SPONTANEOUS_TIMER_PERSISTENCE' if (
                final['marker'] and waiter.poll() is None and
                same_server(marker_row['processes'],final['processes'],waiter.pid) and
                parsed['matches'] and not parsed['errors']) else 'NOT_PROVEN'
            print(json.dumps(report,sort_keys=True),flush=True)
            replay.req(report['status']=='SPONTANEOUS_TIMER_PERSISTENCE',
                       'passive registry timer witness missing')
    finally:
        # Record prior to forced teardown. A successful kill is not natural exit.
        (evidence/'timer-result.json').write_text(json.dumps(report,sort_keys=True))
        for action in ('-k','-w'):
            r=sp.run([server,action],env=env,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=30)
            (evidence/('timer-cleanup'+action+'.log')).write_bytes(r.stdout[-16384:])
            replay.req(r.returncode==0,'cleanup failure')
        if waiter is not None:waiter.wait(timeout=30)
    print('PASS designed delayed persistence; prior 20s red retained, no product fix.')

if __name__=='__main__':
    main(*(Path(x).resolve() for x in sys.argv[1:]))
