"""Actual named desktop normal child exit and independent owner lifetime witness."""
import hashlib,json,os,resource,shutil,stat,subprocess as sp,sys,time
from pathlib import Path
import crash,history,mode_archive,passive,process,idle_startup,desktop_trace,desktop_oracle,desktop_archive
req=desktop_oracle.req
LOG_CAP=8*1024**2
OBS=.05

def read_file(p,cap=LOG_CAP):
    if not p.exists():return b''
    req(p.is_file() and not p.is_symlink() and p.stat().st_size<=cap,'unsafe log/report')
    with p.open('rb') as f:raw=f.read(cap+1)
    req(len(raw)<=cap,'log cap')
    return raw

def active_identity(s,pid):
    rows=[r for r in s['active'] if r['pid']==pid and r['role']=='client' and r['staged']]
    req(len(rows)==1 and not s['unknown'],'exact staged process missing')
    r=rows[0];proc=Path('/proc')/str(pid);state,start=process.proc_identity(proc)
    req(state!='Z' and start==r['start'],'staged process identity changed')
    return dict(pid=pid,start=start)

def alive(s,identity):
    rows=[x for x in s['active'] if x['pid']==identity['pid']]
    req(not s['unknown'],'unknown prefix process state')
    if rows:
        req(len(rows)==1 and rows[0]['staged'] and rows[0]['start']==identity['start'],'PID reused/foreign owner')
        return True
    try:
        state,start=process.proc_identity(Path('/proc')/str(identity['pid']))
        req(start==identity['start'] and state=='Z','unobserved process or PID reuse')
    except (FileNotFoundError,ProcessLookupError):pass
    return False

def run_role(role,pin,archive,case,out,probe):
    case.mkdir(mode=0o700);out.mkdir(mode=0o700)
    install=case/'install';prefix=case/'prefix';home=case/'home';home.mkdir()
    for n in ('config','data','cache'):(home/n).mkdir()
    wine=install/'bin/wine';server=install/'bin/wineserver'
    env={'PATH':'/usr/bin:/bin','HOME':str(home),'XDG_CONFIG_HOME':str(home/'config'),'XDG_DATA_HOME':str(home/'data'),
         'XDG_CACHE_HOME':str(home/'cache'),'DISPLAY':os.environ['DISPLAY'],'XAUTHORITY':os.environ['XAUTHORITY'],
         'WINEPREFIX':str(prefix),'WINEARCH':'win64','WINELOADER':str(wine),'WINESERVER':str(server),
         'WINEDLLOVERRIDES':'winemenubuilder.exe,mscoree,mshtml=d','WINEDEBUG':'-all','LC_ALL':'C','TZ':'UTC'}
    row=dict(role=role,source_run=pin['run'],source_merge=pin['merge'],archive_sha256=pin['outer_sha'],
             cases=[],status='NOT_PROVEN',cleanup_proven=False,frozen_before_cleanup=False)
    fg=None;capture=None;boot=None;commands=[];clean=False
    def save():(out/'result.json').write_text(json.dumps(row,sort_keys=True)+'\n')
    def state():return crash.snapshot(prefix,install)
    def stream():
        selected,r=capture.snapshot()
        req(r['error'] is None and not r['source_sigsegv_message'],'server stream failure/crash marker')
        return selected,r
    def owner_state(owner):
        s=state();req(passive.held_identity(crash.compact(s))==owner,'server owner changed/not held')
        return s
    def client(label,args,limit):
        log=out/(label+'.log')
        with log.open('xb') as f:
            q=sp.Popen([wine,*map(str,args)],env=env,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT)
            commands.append(q)
            deadline=time.monotonic()+limit
            while q.poll() is None:
                read_file(log);stream();req(time.monotonic()<deadline,'client timeout '+label);time.sleep(.1)
            req(q.returncode==0,'failed '+label);req(history.CRASH.encode() not in read_file(log),'source crash in client')
        return q
    try:
        row['archive_inner']=desktop_archive.extract(archive,pin,install,case)
        row['staged_server_sha']=mode_archive.sha(server);row['staged_loader_sha']=mode_archive.sha(wine)
        with (out/'version.log').open('xb') as f:
            rc=sp.run([wine,'--version'],env=env,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT,timeout=15).returncode
        req(rc==0 and read_file(out/'version.log').strip()==b'wine-12.0-rc1' and not prefix.exists(),'version/fresh fixture')
        prefix.mkdir(mode=0o700);row['directory_before_server']=idle_startup.prepare(prefix)
        fg=sp.Popen([server,'-f','-d1','-p45'],env=env,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,bufsize=0)
        capture=desktop_trace.Capture(fg.stdout)
        deadline=time.monotonic()+15;owner=None
        while time.monotonic()<deadline:
            stream();req(fg.poll() is None,'foreground exited at startup')
            now=passive.held_identity(crash.compact(state()))
            if now:
                req(now['pid']==fg.pid,'foreground holder mismatch')
                dev,ino=now['prefix'];sock=Path('/tmp')/f'.wine-{os.getuid()}'/f'server-{dev:x}-{ino:x}'/'socket'
                if sock.exists() and stat.S_ISSOCK(sock.lstat().st_mode) and sock.resolve()==sock and idle_startup.server_ready(prefix):
                    owner=now;break
            time.sleep(.05)
        req(owner is not None and not (prefix/'dosdevices').exists() and not any((prefix/n).exists() for n in history.HIVES),'server-created desktop fixture not proven')
        row['directory_after_server_before_boot']=idle_startup.directory_state(prefix);row['server_owner']=owner;save()
        boot=client('boot',['wineboot.exe','--init'],180)
        req(b'could not open working directory' not in read_file(out/'boot.log'),'invalid boot fixture')
        for mode in desktop_oracle.MODES:
            name='dot-idle-'+mode
            report=out/(mode+'.txt');log=out/(mode+'.log')
            req(not report.exists(),'stale child report')
            _,start_stream=stream();first_event=len(start_stream['process_events'])
            start=time.monotonic();c=dict(mode=mode,name=name,external_close_or_kill=False,samples=[],owner_exit_elapsed=None)
            row['cases'].append(c)
            def elapsed():return round(time.monotonic()-start,4)
            def events():return stream()[1]['process_events'][first_event:]
            def snap():
                s=owner_state(owner)
                req(len(c['samples'])<900,'observation bound')
                return s
            def evidence_sample(s,ca,oa):
                x=dict(elapsed=elapsed(),child_alive=ca,owner_alive=oa,server=crash.compact(s))
                c['samples'].append(x)
            # Absolute controlled Z paths, no shell evaluation, no user data.
            z=lambda p:'Z:'+str(p).replace('/','\\')
            with log.open('xb') as f:
                q=sp.Popen([wine,'explorer.exe',f'/desktop={name},800x600',z(probe),mode,name,z(report)],
                           env=env,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT)
                commands.append(q);c['launcher_host']=q.pid;deadline=time.monotonic()+20
                while True:
                    stream();read_file(log);raw=read_file(report,4096)
                    if b'CHILD_FAIL' in raw and raw.endswith(b'\n'):
                        req(False,'child reported failure before READY; inspect bounded report')
                    if raw.endswith(b'\n') and raw.count(b'\n')==1:
                        r=desktop_oracle.receipt(raw,mode,name);break
                    req(time.monotonic()<deadline and q.poll() is None,'child ready missing')
                    time.sleep(OBS)
                e=events();ctid,ch=desktop_oracle.mapping(e,r['child_win']);otid,oh=desktop_oracle.mapping(e,r['owner_win'])
                req(oh==q.pid,'desktop owner not direct staged explorer process')
                s=snap();child=active_identity(s,ch);manager=active_identity(s,oh)
                req((Path('/proc')/str(oh)/'comm').read_text().strip()=='explorer.exe','host owner role')
                c.update(r,child_host=ch,owner_host=oh,child_start=child['start'],owner_start=manager['start'],
                         child_alive_when_ready=True,owner_alive_when_child_ready=True,same_owner_before_child_exit=True,same_server=True)
                evidence_sample(s,True,True);save()
                deadline=time.monotonic()+12
                while True:
                    s=snap();ca=alive(s,child);oa=alive(s,manager);evidence_sample(s,ca,oa)
                    if not ca:
                        c['child_exit_elapsed']=elapsed()
                        c['late_enumerated_count']=desktop_oracle.receipt(read_file(report,4096),mode,name,True)['late_enumerated_count']
                        c['child_exit_proven']=True
                        if not oa and c['owner_exit_elapsed'] is None:c['owner_exit_elapsed']=elapsed()
                        break
                    if not oa:
                        req(mode=='explicit0','owner exited before child')
                        if c['owner_exit_elapsed'] is None:
                            desktop_oracle.receipt(read_file(report,4096),mode,name,True)
                            req(['self_exit',ctid,'ffffffff',0] in events(),'child normal exit not begun before immediate owner close')
                            c['owner_exit_elapsed']=elapsed()
                            c['owner_exit_during_child_os_teardown']=True
                            c['child_done_before_owner_exit']=True
                    req(time.monotonic()<deadline,'child timeout')
                    time.sleep(OBS)
                deadline=time.monotonic()+8.2
                while c['owner_exit_elapsed'] is None:
                    s=snap();ca=alive(s,child);oa=alive(s,manager);evidence_sample(s,ca,oa)
                    req(not ca,'child identity resurrected')
                    if not oa:c['owner_exit_elapsed']=elapsed();break
                    if time.monotonic()>=deadline:break
                    time.sleep(OBS)
                c['observed_after_child_exit']=elapsed()-c['child_exit_elapsed']
                c['owner_still_alive_at_bound']=c['owner_exit_elapsed'] is None and alive(snap(),manager)
                if c['owner_exit_elapsed'] is not None:
                    c['owner_rc']=q.wait(timeout=2)
                    # Bounded wait for trace reader to account for death event.
                    until=time.monotonic()+2
                    while ['died',r['owner_win']] not in events() and time.monotonic()<until:time.sleep(OBS)
                else:c['owner_rc']=None
                # Freeze case-specific event list before later case or cleanup.
                e=events();c['events']=e
                c['status']=desktop_oracle.verdict(mode,role,c,e);save()
                req(c['status']!='OWNER_HELD_UNEXPECTED','unexpected held desktop')
            req(history.CRASH.encode() not in read_file(log),'source crash in desktop log')
        row['status']='DESKTOP_ROUTE_OBSERVATIONS_COMPLETE'
    except Exception as e:
        row['failure']=str(e)
    finally:
        # Receipt precedes all cleanup. No post-cleanup event enters case oracle.
        if capture:
            selected,r=capture.snapshot()
            (out/'frozen-server.log').write_bytes(selected)
            (out/'frozen-server-stream.json').write_text(json.dumps(r,sort_keys=True)+'\n')
            if r['error'] or r['source_sigsegv_message']:row['status']='NOT_PROVEN'
        row['frozen_before_cleanup']=True;save()
        try:
            if prefix.exists():
                before=state()
                if not process.quiescent(before,before['identity']):crash.cleanup(prefix,install,env,row)
                one=state();time.sleep(.2);two=state()
                clean=process.quiescent(one,one['identity']) and process.quiescent(two,one['identity'])
            else:clean=True
            if fg:row['foreground_rc_after_cleanup']=fg.wait(timeout=5)
            for q in commands:
                if q.poll() is None:q.wait(timeout=5)
        except Exception as e:row['cleanup_failure']=str(e);clean=False
        if capture:
            row['stream_reader_joined']=capture.join(5)
            selected,r=capture.snapshot();(out/'server.log').write_bytes(selected);(out/'server-stream.json').write_text(json.dumps(r,sort_keys=True)+'\n')
            if not row['stream_reader_joined']:clean=False
        row['cleanup_proven']=clean;save()
        if clean:shutil.rmtree(case)
    return row

def main():
    req(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_ACTIONS')=='true','hosted only')
    req({l.split(':')[0].strip() for l in Path('/proc/net/dev').read_text().splitlines()[2:]}=={'lo'},'private network')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    pins,downloads,work,out,probe=map(Path,sys.argv[1:])
    req(all(x.is_dir() and not x.is_symlink() and x.resolve()==x for x in (downloads,work,out)),'unsafe roots')
    req(len({downloads,work,out})==3 and all(a not in b.parents for a in (downloads,work,out) for b in (downloads,work,out) if a!=b),'overlapping roots')
    req(probe.is_file() and not probe.is_symlink() and probe.stat().st_size<=8*1024**2,'invalid test binary')
    desktop_oracle.pe64_gui(probe.read_bytes())
    pins=desktop_archive.read_pins(pins);rows=[]
    for role in ('baseline','candidate'):
        rows.append(run_role(role,pins[role],downloads/(role+'-package.zip'),work/'case',out/role,probe))
        if not rows[-1]['cleanup_proven']:break
    status='NO_COMPLETE_DESKTOP_COMPARISON'
    if len(rows)==2 and all(r['status']=='DESKTOP_ROUTE_OBSERVATIONS_COMPLETE' and r['cleanup_proven'] and len(r['cases'])==3 for r in rows):
        status='TARGETED_DESKTOP_TIMEOUT_RED_GREEN' if rows[0]['cases'][-1]['status']=='BASELINE_DEFAULT_HELD_RED' else 'CANDIDATE_GREEN_BASELINE_DEFAULT_RED_NOT_REPRODUCED'
    summary=dict(status=status,roles=[dict(role=r['role'],status=r['status'],cleanup_proven=r['cleanup_proven'],cases=[dict(mode=c['mode'],status=c.get('status')) for c in r['cases']]) for r in rows],historical_sigsegv_cause='NOT_ESTABLISHED',global_server_natural_exit_claimed=False)
    (out/'summary.json').write_text(json.dumps(summary,sort_keys=True)+'\n');print(json.dumps(summary,sort_keys=True))
    return 0 if status!='NO_COMPLETE_DESKTOP_COMPARISON' else 2
if __name__=='__main__':sys.exit(main())
