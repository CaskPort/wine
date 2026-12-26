#!/usr/bin/env python3
"""Sealed B2 old/new prefix comparison, durable gate and independent release.
No explicit flush; natural server release and separately forced teardown never mix.
"""
import hashlib,json,os,resource,shutil,subprocess as sp,sys,time
from pathlib import Path
import crash,history,passive,passive_run,durable_oracle as oracle,process,pair
OLD=crash.OLD
HIVES=history.HIVES
EXPORTS={'HKLM':r'HKEY_LOCAL_MACHINE','HKCU':r'HKEY_CURRENT_USER','HKU-default':r'HKEY_USERS\.Default'}
FILES={'version.log','boot.log','probe-32.log','probe-64.log','HKLM.log','HKCU.log','HKU-default.log','session-end.log',
       'HKLM.reg','HKCU.reg','HKU-default.reg',*HIVES,'snapshot.json','result.json'}
req=oracle.req

def run_case(z,pin,case,out,probes):
    case.mkdir(mode=0o700);out.mkdir(mode=0o700);stage=case/'stage';stage.mkdir()
    install=case/'install';prefix=case/'prefix';home=case/'home';home.mkdir()
    for n in ('config','data','cache'):(home/n).mkdir()
    OLD['extract_verified'](z,pin,install,case)
    wine=install/'bin/wine';server=install/'bin/wineserver'
    req(wine.is_file() and server.is_file() and not prefix.exists(),'not fresh verified install')
    env={'PATH':'/usr/bin:/bin','HOME':str(home),'XDG_CONFIG_HOME':str(home/'config'),'XDG_DATA_HOME':str(home/'data'),
         'XDG_CACHE_HOME':str(home/'cache'),'DISPLAY':os.environ['DISPLAY'],'XAUTHORITY':os.environ['XAUTHORITY'],
         'WINEPREFIX':str(prefix),'WINEARCH':'win64','WINELOADER':str(wine),'WINESERVER':str(server),
         'WINEDLLOVERRIDES':'winemenubuilder.exe,mscoree,mshtml=d','WINEDEBUG':'-all','LC_ALL':'C','TZ':'UTC'}
    row=dict(source_merge=pin[0],source_run=pin[1],archive_sha256=pin[3],explicit_flush=False,observations=[],commands=[],status='NOT_RUN',capture_route=None,cleanup_proven=False,natural_release=False,forced_cleanup=False)
    clean=False;start=time.monotonic();last=None;phase='setup';snapshot_record=None
    def save():(stage/'result.json').write_text(json.dumps(row,sort_keys=True)+'\n')
    def observe():
        nonlocal last
        try:s=crash.compact(crash.snapshot(prefix,install))
        except (OSError,process.Unknown) as e:s={'observation_error':type(e).__name__}
        marker=(phase,s)
        if marker!=last:
            req(len(row['observations'])<1024,'observation cap')
            row['observations'].append(dict(elapsed=round(time.monotonic()-start,3),phase=phase,**s));last=marker;save()
        return s
    def crash_marker():
        hits=[]
        for p in sorted(stage.glob('*.log')):
            with p.open('rb') as f:raw=f.read(1024*1024+1)
            req(len(raw)<=1024*1024,'log size cap')
            if history.CRASH.encode() in raw:hits.append(p.name)
        row['source_sigsegv_message']=bool(hits);row['crash_logs']=hits
        return bool(hits)
    def client(label,args,limit):
        nonlocal phase
        phase=label;log=stage/(label+'.log');observe()
        with log.open('xb') as f:
            proc=sp.Popen([str(wine),*map(str,args)],env=env,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT)
            record=dict(label=label,pid=proc.pid,started_elapsed=round(time.monotonic()-start,3));row['commands'].append(record)
            deadline=time.monotonic()+limit
            try:
                while proc.poll() is None:
                    observe();req(log.stat().st_size<=1024*1024,'client log limit');req(time.monotonic()<deadline,'client timeout '+label);time.sleep(.05)
                record['rc']=proc.returncode;record['ended_elapsed']=round(time.monotonic()-start,3);observe();save()
            except BaseException:
                # Only explicitly owned direct client; prefix cleanup separately.
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=2)
                    except sp.TimeoutExpired:proc.kill();proc.wait(timeout=5)
                record['rc']=proc.returncode;record['aborted']=True;save();raise
        if crash_marker():raise RuntimeError('SOURCE_SIGSEGV_MESSAGE_OBSERVED')
        req(record['rc']==0,'client failed '+label)
        return log
    def two_free(identity):
        first=crash.snapshot(prefix,install);time.sleep(.2);second=crash.snapshot(prefix,install)
        row['snapshot_state']=[crash.compact(first),crash.compact(second)]
        return process.quiescent(first,identity) and process.quiescent(second,identity)
    def capture(route):
        nonlocal snapshot_record
        proof=passive.durable_hives(prefix);req(passive.valid(proof),'quiescent hives not valid')
        identity=row['passive']['boot_owner']['prefix']
        req(two_free(identity),'snapshot not independently quiescent')
        reg={}
        for n in HIVES:
            data=OLD['safe_read'](prefix,n);req(hashlib.sha256(data).hexdigest()==proof[n]['sha256'],'hive changed after proof')
            (stage/n).write_bytes(data);reg[n]=OLD['registry'](data,'hive')
        for name in EXPORTS:
            data=OLD['safe_read'](stage,name+'.reg');reg[name]=OLD['registry'](data,'export')
        inv=OLD['inventory'](prefix)
        req('drive_c/windows/system32' in inv and 'drive_c/windows/syswow64' in inv,'expected architecture dirs missing')
        for n in HIVES:req(inv[n]['type']=='file' and inv[n]['sha256']==proof[n]['sha256'],'inventory hive mismatch')
        req(two_free(identity),'release changed during inventory')
        req(not crash_marker(),'source crash before comparison')
        snapshot_record=dict(registry=reg,inventory=inv)
        (stage/'snapshot.json').write_text(json.dumps(snapshot_record,ensure_ascii=False,sort_keys=True)+'\n')
        row.update(capture_route=route,snapshot_quiescent=True,snapshot_hives_valid=True,final_hives=proof)
    try:
        with (stage/'version.log').open('xb') as f:rc=sp.run([wine,'--version'],env=env,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT,timeout=15).returncode
        req(rc==0 and not prefix.exists() and (stage/'version.log').read_text().strip()=='wine-12.0-rc1','wrong version or nonfresh prefix')
        start=time.monotonic();client('boot',['wineboot.exe','--init'],180)
        for abi in (32,64):
            log=client(f'probe-{abi}',[probes/f'probe-{abi}.exe'],45)
            req(log.read_text().splitlines().count(f'wow64-probe-ok:{abi}')==1,'ABI marker missing')
        for name,key in EXPORTS.items():
            target=stage/(name+'.reg');client(name,['reg.exe','export',key,'Z:'+str(target).replace('/','\\'),'/y'],60)
            OLD['registry'](OLD['safe_read'](stage,target.name),'export')
        # Same original probes/exports complete before durable-hive gate. The
        # helper's after_direct field in this lane refers to last export exit.
        phase='passive-after-exports';boundary=time.monotonic();row['passive_boundary']='last_registry_export_exit';observe()
        status=passive.observe(row,start,boundary,observe,lambda:passive.durable_hives(prefix),crash_marker,save)
        row['durable_gate_status']=status;row['status']=status
        if status=='NATURAL_FREE_VALID_HIVES':
            row['natural_release']=True;clean=two_free(row['passive']['boot_owner']['prefix'])
            req(clean,'natural free changed');capture('NATURAL_FREE_BEFORE_REQUEST')
        elif status=='VALID_HIVES_WHILE_HELD':
            # No blanket kill or force; source may still end a window's process
            # after WM_ENDSESSION. Natural here means independent server release
            # without forced wineserver cleanup, not each Windows app exiting itself.
            client('session-end',oracle.SESSION_END_ARGS,60)
            phase='passive-session-end';deadline=time.monotonic()+45;prior_free=None;shutdown=[];owner=row['passive']['boot_owner'];row['shutdown_samples']=shutdown
            while True:
                s=observe();h=passive.durable_hives(prefix);now=time.monotonic()
                status=oracle.shutdown_state(owner,s,h,crash_marker(),now>=deadline)
                item=dict(elapsed=round(now-start,3),process=s,hives=h,status=status);shutdown.append(item);req(len(shutdown)<=300,'shutdown observation cap');save()
                if status in ('FREE_VALID','FREE_MISSING'):
                    if prior_free is not None and prior_free['status']==status and prior_free['hives']==h:
                        status='NATURAL_FREE_AFTER_SESSION_END' if status=='FREE_VALID' else 'NATURAL_FREE_AFTER_SESSION_END_HIVES_MISSING';break
                    prior_free=item
                    if now>=deadline:status='NATURAL_RELEASE_NOT_STABLE';break
                elif status=='WAITING_HELD':
                    if prior_free is not None:status='OWNER_NOT_PROVEN';break
                else:break
                time.sleep(min(.2,max(0,deadline-time.monotonic())))
            row['status']=status
            if status=='NATURAL_FREE_AFTER_SESSION_END':
                row['natural_release']=True;clean=two_free(owner['prefix']);req(clean,'natural release changed');capture(status)
            elif status=='HELD_VALID_AFTER_SESSION_END':
                # Only this fully observed held-valid route may obtain a separate
                # forced-after-durable report. Forced cleanup is never natural.
                phase='forced-cleanup-after-held-valid';row['pre_forced_hives']=passive.durable_hives(prefix)
                req(passive.valid(row['pre_forced_hives']),'held hives changed before cleanup')
                crash.cleanup(prefix,install,env,row);row['forced_cleanup']='forced_cleanup_kill_rc' in row
                req(row['forced_cleanup'],'held lane no explicit forced cleanup receipt')
                clean=two_free(owner['prefix']);req(clean,'forced cleanup not independently free');capture('FORCED_AFTER_DURABLE_HELD')
    except Exception as e:
        row['failure']=str(e)
        try:crashed=crash_marker()
        except Exception as log_error:row['log_evidence_failure']=str(log_error);crashed=False
        if crashed:row['status']='SOURCE_SIGSEGV_MESSAGE_OBSERVED'
        elif row['status'] in ('NOT_RUN','VALID_HIVES_WHILE_HELD'):row['status']='DIAGNOSTIC_FAILED'
    finally:
        if not clean:
            try:
                if prefix.exists():crash.cleanup(prefix,install,env,row)
                row['forced_cleanup']='forced_cleanup_kill_rc' in row
                first=crash.snapshot(prefix,install);time.sleep(.2);second=crash.snapshot(prefix,install)
                clean=process.quiescent(first,first['identity']) and process.quiescent(second,first['identity'])
            except Exception as e:row['cleanup_failure']=str(e)
        row['cleanup_proven']=clean
        try:
            if crash_marker() and row['status']!='SOURCE_SIGSEGV_MESSAGE_OBSERVED':
                row['pre_final_status']=row['status'];row['status']='SOURCE_SIGSEGV_MESSAGE_OBSERVED'
        except Exception as e:row['log_evidence_failure']=str(e);row['failure']=str(e)
        save();(out/'result.json').write_bytes(OLD['safe_read'](stage,'result.json'))
        for name in sorted(FILES-{'result.json'}):
            if (stage/name).exists() or (stage/name).is_symlink():
                if name.endswith('.log') and (stage/name).lstat().st_size>1024*1024:
                    row.setdefault('omitted_logs',[]).append(name);continue
                (out/name).write_bytes(OLD['safe_read'](stage,name))
        if row.get('omitted_logs'):
            save();(out/'result.json').write_bytes(OLD['safe_read'](stage,'result.json'))
        if clean:shutil.rmtree(case)
    return row,snapshot_record,clean

def main():
    req(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_ACTIONS')=='true','hosted only')
    req({l.split(':')[0].strip() for l in Path('/proc/net/dev').read_text().splitlines()[2:]}=={'lo'},'private network required')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0));old,new,hist,prior,passive_zip,out,work,probes=map(Path,sys.argv[1:])
    req(out.is_dir() and work.is_dir() and not out.is_symlink() and not work.is_symlink(),'bad roots')
    req(out.resolve()!=work.resolve() and out.resolve() not in work.resolve().parents and work.resolve() not in out.resolve().parents,'overlap')
    (out/'historical-red.json').write_text(json.dumps(history.verify(hist),sort_keys=True)+'\n')
    (out/'prior-pair.json').write_text(json.dumps(passive_run.prior_pair(prior),sort_keys=True)+'\n')
    _,receipt=oracle.prior_passive(passive_zip);(out/'prior-passive.json').write_text(json.dumps(receipt,sort_keys=True)+'\n')
    rows=[];snapshots=[]
    for label,z,pin in zip(('old','new'),(old,new),crash.INSTALL['PINS']):
        row,snap,clean=run_case(z,pin,work/'case',out/label,probes);rows.append(row);snapshots.append(snap)
        if not clean:raise RuntimeError('unverified cleanup; retain case outside evidence and stop')
    summary=dict(old=rows[0]['status'],new=rows[1]['status'],capture_routes=[r['capture_route'] for r in rows],historical_red_retained=True)
    try:scope=oracle.route_scope(*rows)
    except RuntimeError as e:scope='NO_COMPARISON';summary['reason']=str(e)
    summary['scope']=scope
    if scope in ('NATURAL_RELEASE_REPORT_ONLY','FORCED_AFTER_DURABLE_REPORT_ONLY_NOT_NATURAL'):
        req(all(s is not None for s in snapshots),'missing snapshot')
        comparison=OLD['compare'](*snapshots);comparison['capture_scope']=scope
        (out/'comparison.json').write_text(json.dumps(comparison,ensure_ascii=False,sort_keys=True)+'\n')
        summary['registry_changes']={k:len(v['key_or_value_diff']) for k,v in comparison['registry'].items()};summary['file_changes']=len(comparison['files'])
    (out/'comparison-status.json').write_text(json.dumps(summary,sort_keys=True)+'\n');print(json.dumps(summary,sort_keys=True),flush=True)
    return 0 if scope in ('NATURAL_RELEASE_REPORT_ONLY','FORCED_AFTER_DURABLE_REPORT_ONLY_NOT_NATURAL') else 2

if __name__=='__main__':sys.exit(main())
