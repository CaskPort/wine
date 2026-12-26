"""Archive-only ordinary boot and separate direct foreground idle policy control."""
import hashlib,json,os,resource,shutil,stat,subprocess as sp,sys,time
from pathlib import Path
import crash,history,mode_archive,passive,process,idle_oracle,idle_stream,idle_startup
req=idle_oracle.req
BOUND=100
LOG_CAP=8*1024**2

def read_log(path):
    if not path.exists():return b''
    req(path.is_file() and not path.is_symlink() and path.stat().st_size<=LOG_CAP,'unsafe log')
    return path.read_bytes()

def run_case(lane,pin,archive,case,out):
    case.mkdir(mode=0o700);out.mkdir(mode=0o700)
    install=case/'install';prefix=case/'prefix';home=case/'home';home.mkdir()
    for n in ('config','data','cache'):(home/n).mkdir()
    wine=install/'bin/wine';server=install/'bin/wineserver'
    env={'PATH':'/usr/bin:/bin','HOME':str(home),'XDG_CONFIG_HOME':str(home/'config'),'XDG_DATA_HOME':str(home/'data'),
         'XDG_CACHE_HOME':str(home/'cache'),'DISPLAY':os.environ['DISPLAY'],'XAUTHORITY':os.environ['XAUTHORITY'],
         'WINEPREFIX':str(prefix),'WINEARCH':'win64','WINELOADER':str(wine),'WINESERVER':str(server),
         'WINEDLLOVERRIDES':'winemenubuilder.exe,mscoree,mshtml=d','WINEDEBUG':'-all','LC_ALL':'C','TZ':'UTC'}
    row=dict(lane=lane,status='NOT_PROVEN',source_merge=pin['merge'],source_run=pin['run'],archive_sha256=pin['outer_sha'],
             commands=[],observations=[],samples=[],external_shutdown_request=False,explicit_flush=False,
             frozen_before_cleanup=False,cleanup_proven=False,forced_cleanup=False)
    start=time.monotonic();fg=None;boot=None;clean=False;capture=None;boot_file=None
    def elapsed():return round(time.monotonic()-start,3)
    def save():(out/'result.json').write_text(json.dumps(row,sort_keys=True)+'\n')
    def state():
        raw=crash.snapshot(prefix,install)
        return dict(crash.compact(raw),client_roles=idle_startup.client_roles(raw))
    def stream():
        if capture is None:return b'',None
        return capture.snapshot()
    def stream_ok():
        _,receipt=stream()
        req(receipt is None or receipt['error'] is None,'foreground stream incomplete or over budget')
    def crashed():
        _,receipt=stream()
        return history.CRASH.encode() in read_log(out/'boot.log') or bool(receipt and receipt['source_sigsegv_message'])
    def observe():
        s=state()
        if not row['observations'] or s!={k:v for k,v in row['observations'][-1].items() if k!='elapsed'}:
            req(len(row['observations'])<1024,'observation cap')
            row['observations'].append(dict(elapsed=elapsed(),**s))
        return s
    try:
        row['archive_inner']=mode_archive.extract(archive,pin,install,case)
        row['staged_server_sha']=mode_archive.sha(server);row['staged_loader_sha']=mode_archive.sha(wine)
        req(not prefix.exists(),'ordinary prefix not fresh')
        with (out/'version.log').open('xb') as f:
            rc=sp.run([wine,'--version'],env=env,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT,timeout=15).returncode
        req(rc==0 and read_log(out/'version.log').strip()==b'wine-12.0-rc1' and not prefix.exists(),'version/prefix')
        start=time.monotonic()
        if lane=='foreground_idle45_drive_c':
            # Separate intentional launch alteration: empty directory only;
            # no prior boot or registry data. Socket readiness by stat, not connect.
            prefix.mkdir(mode=0o700)
            row['directory_before_server']=idle_startup.prepare(prefix)
            req(not any((prefix/n).exists() for n in history.HIVES),'preexisting hive')
            row['startup_intervention']='only_empty_drive_c_before_server'
            fg=sp.Popen([server,'-f','-d1','-p45'],env=env,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,bufsize=0)
            capture=idle_stream.Capture(fg.stdout)
            row['commands'].append(dict(label='foreground_server',pid=fg.pid,args=['-f','-d1','-p45'],started_elapsed=elapsed()))
            deadline=time.monotonic()+15
            while True:
                s=observe();owner=passive.held_identity(s)
                stream_ok();req(not crashed() and fg.poll() is None and time.monotonic()<deadline,'foreground startup failed')
                if owner is not None:
                    req(owner['pid']==fg.pid,'foreground startup owner mismatch')
                    dev,ino=owner['prefix']
                    sock=Path('/tmp')/f'.wine-{os.getuid()}'/f'server-{dev:x}-{ino:x}'/'socket'
                    try:
                        st=sock.lstat()
                        req(stat.S_ISSOCK(st.st_mode) and st.st_uid==os.getuid() and sock.resolve()==sock,'unsafe socket')
                        # init_registry must have created the directories,
                        # not the fixture and not a later Wine client.
                        if idle_startup.server_ready(prefix):
                            row['directory_after_server_before_boot']=idle_startup.directory_state(prefix)
                            row['preboot_owner']=owner
                            req(not (prefix/'dosdevices').exists() and not any((prefix/n).exists() for n in history.HIVES),'unexpected preboot client or hives')
                            break
                    except FileNotFoundError:pass
                time.sleep(.05)
        boot_file=(out/'boot.log').open('xb')
        boot=sp.Popen([wine,'wineboot.exe','--init'],env=env,stdin=sp.DEVNULL,stdout=boot_file,stderr=sp.STDOUT)
        b=dict(label='boot',pid=boot.pid,args=['wineboot.exe','--init'],started_elapsed=elapsed());row['commands'].append(b)
        deadline=time.monotonic()+180
        while boot.poll() is None:
            observe();req(time.monotonic()<deadline,'boot timeout');read_log(out/'boot.log');stream_ok();time.sleep(.1)
        b.update(rc=boot.returncode,ended_elapsed=elapsed());observe()
        row['directory_after_boot']=idle_startup.directory_state(prefix)
        row['cwd_warning_count']=read_log(out/'boot.log').count(b'could not open working directory')
        req(boot.returncode==0,'boot failed')
        if crashed():row['status']='SOURCE_SIGSEGV_MESSAGE_OBSERVED'
        else:
            owner,first=passive.initial_owner(row['observations']);row.update(owner=owner,first_lock_elapsed=first)
            if fg is not None:req(owner['pid']==fg.pid,'foreground owner mismatch')
            deadline=time.monotonic()+BOUND
            while True:
                s=observe();h=passive.durable_hives(prefix)
                sample=dict(elapsed=elapsed(),process=s,hives=h,crash=crashed())
                row['samples'].append(sample)
                req(len(row['samples'])<=501,'sample cap')
                fgrc=fg.poll() if fg is not None else None
                selected,receipt=stream();stream_ok()
                # rc0 alone is insufficient while unread bytes remain in the
                # pipe. Do not evaluate missing markers until actual EOF.
                effective_rc=fgrc if receipt is None or receipt['eof'] else None
                status=idle_oracle.verdict('foreground_idle45',owner,row['samples'],boot.returncode,fg.pid if fg else None,effective_rc,selected)
                sample['stream']=receipt
                sample['foreground_rc']=fgrc
                row['status']=status
                row['observation_bound_reached']=time.monotonic()>=deadline
                save()
                if status in ('SOURCE_SIGSEGV_MESSAGE_OBSERVED','OWNER_NOT_PROVEN','FOREGROUND_NONZERO_EXIT','FOREGROUND_EXIT_OWNER_MISMATCH','FOREGROUND_IDLE_TRACE_INCOMPLETE'):break
                if status in ('NO_REQUEST_RELEASE_VALID_HIVES_EXIT_CODE_UNKNOWN','FOREGROUND_IDLE45_EXIT0_VALID_HIVES'):break
                if row['observation_bound_reached']:break
                time.sleep(.25)
            row['foreground_rc_before_cleanup']=fg.poll() if fg else None
            # Retain actual durable contents before any cleanup; two matching
            # stable receipts required, with subsequent hash-preserving read.
            if idle_oracle.stable_hives(row['samples']):
                h=row['samples'][-1]['hives']
                for n in history.HIVES:
                    raw=crash.OLD['safe_read'](prefix,n)
                    req(hashlib.sha256(raw).hexdigest()==h[n]['sha256'],'hive changed at freeze')
                    req('#arch=win64' in crash.OLD['registry'](raw,'hive')['metadata'],'hive architecture')
                    (out/n).write_bytes(raw)
                req(passive.durable_hives(prefix)==h,'hives changed during freeze')
                row['frozen_hives']=h
    except Exception as e:
        row['failure']=str(e)
        try:row['status']='SOURCE_SIGSEGV_MESSAGE_OBSERVED' if crashed() else 'NOT_PROVEN'
        except Exception as e2:row['log_failure']=str(e2);row['status']='NOT_PROVEN'
    finally:
        # Freeze before *any* cleanup signal or additional Wine process.
        try:
            row['frozen_log_sha256']={}
            for n in ('boot.log',):
                if (out/n).exists():
                    raw=read_log(out/n);(out/('frozen-'+n)).write_bytes(raw)
                    row['frozen_log_sha256'][n]=hashlib.sha256(raw).hexdigest()
            if capture is not None:
                selected,receipt=stream()
                (out/'frozen-server.log').write_bytes(selected)
                (out/'frozen-server-stream.json').write_text(json.dumps(receipt,sort_keys=True)+'\n')
                row['frozen_log_sha256']['server.log']=receipt['selected_sha256']
                row['frozen_stream']=receipt
                if receipt['error'] or (row['status']=='FOREGROUND_IDLE45_EXIT0_VALID_HIVES' and not receipt['eof']):
                    row['status']='NOT_PROVEN'
        except Exception as e:row['freeze_failure']=str(e);row['status']='NOT_PROVEN'
        row['frozen_before_cleanup']=True;row['freeze_elapsed']=elapsed();save()
        try:
            if boot is not None and boot.poll() is None:
                boot.terminate()
                try:boot.wait(timeout=2)
                except sp.TimeoutExpired:boot.kill();boot.wait(timeout=5)
                row['aborted_boot_after_freeze']=True
            if prefix.exists():
                pre=crash.snapshot(prefix,install)
                if not process.quiescent(pre,pre['identity']):
                    crash.cleanup(prefix,install,env,row)
                    row['forced_cleanup']='forced_cleanup_kill_rc' in row
                first=crash.snapshot(prefix,install);time.sleep(.2);second=crash.snapshot(prefix,install)
                clean=process.quiescent(first,first['identity']) and process.quiescent(second,first['identity'])
            else:clean=True
            if fg is not None:row['foreground_rc_after_cleanup']=fg.wait(timeout=5)
        except Exception as e:row['cleanup_failure']=str(e);clean=False
        if capture is not None:
            row['stream_reader_joined_after_cleanup']=capture.join(5)
            selected,receipt=stream()
            (out/'server.log').write_bytes(selected)
            (out/'server-stream.json').write_text(json.dumps(receipt,sort_keys=True)+'\n')
            if not row['stream_reader_joined_after_cleanup']:clean=False
        if boot_file:boot_file.close()
        row['cleanup_proven']=clean;save()
        if clean:shutil.rmtree(case)
    return row

def main():
    req(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_ACTIONS')=='true','hosted only')
    req({l.split(':')[0].strip() for l in Path('/proc/net/dev').read_text().splitlines()[2:]}=={'lo'},'private network')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    pinpath,downloads,work,out=map(Path,sys.argv[1:])
    req(all(x.is_dir() and not x.is_symlink() and x.resolve()==x for x in (downloads,work,out)),'unsafe roots')
    req(len({downloads,work,out})==3 and all(a not in b.parents for a in (downloads,work,out) for b in (downloads,work,out) if a!=b),'overlapping roots')
    pin=mode_archive.read_pins(pinpath)['baseline'];rows=[]
    for lane in ('foreground_idle45_drive_c',):
        rows.append(run_case(lane,pin,downloads/'baseline-package.zip',work/'case',out/lane))
        if not rows[-1]['cleanup_proven']:break
    summary=dict(lanes=[{k:r[k] for k in ('lane','status','frozen_before_cleanup','cleanup_proven','forced_cleanup')} for r in rows],
                 historical_crash_root_cause='NOT_ESTABLISHED',normal_application_exit_not_claimed=True,comparison_scope='single_new_foreground_skeleton_vs_sealed_prior_empty_and_ordinary')
    (out/'summary.json').write_text(json.dumps(summary,sort_keys=True)+'\n');print(json.dumps(summary,sort_keys=True))
    # Held is a bounded observation, not successful natural shutdown.
    admitted={'NO_REQUEST_RELEASE_VALID_HIVES_EXIT_CODE_UNKNOWN','FOREGROUND_IDLE45_EXIT0_VALID_HIVES','HELD_VALID_AT_BOUND'}
    return 0 if len(rows)==1 and all(r['cleanup_proven'] and r['status'] in admitted and (r['status']!='HELD_VALID_AT_BOUND' or r.get('observation_bound_reached') is True) for r in rows) else 2

if __name__=='__main__':sys.exit(main())
