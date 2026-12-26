"""Actual mode probe with independent volatile record and durable-prefix witnesses."""
import hashlib,json,os,resource,shutil,subprocess as sp,sys,time
from pathlib import Path
import crash,history,process,passive,mode_archive,mode_oracle
req=mode_oracle.req
LOG_CAP=8*1024**2
def run_case(role,pin,archive,case,out,probes):
    case.mkdir(mode=0o700);out.mkdir(mode=0o700)
    install=case/'install';prefix=case/'prefix';home=case/'home';home.mkdir()
    for name in ('config','data','cache'):(home/name).mkdir()
    env={'PATH':'/usr/bin:/bin','HOME':str(home),'XDG_CONFIG_HOME':str(home/'config'),'XDG_DATA_HOME':str(home/'data'),
         'XDG_CACHE_HOME':str(home/'cache'),'DISPLAY':os.environ['DISPLAY'],'XAUTHORITY':os.environ['XAUTHORITY'],
         'WINEPREFIX':str(prefix),'WINEARCH':'win64','WINELOADER':str(install/'bin/wine'),'WINESERVER':str(install/'bin/wineserver'),
         'WINEDLLOVERRIDES':'winemenubuilder.exe,mscoree,mshtml=d','WINEDEBUG':'-all','LC_ALL':'C','TZ':'UTC'}
    row=dict(role=role,source_merge=pin['merge'],source_run=pin['run'],archive_sha256=pin['outer_sha'],explicit_flush=False,
             status='NOT_PROVEN',observations=[],commands=[],mode_receipts=[],cleanup_proven=False)
    start=time.monotonic();phase='setup';last=None;clean=False
    def save():(out/'result.json').write_text(json.dumps(row,sort_keys=True)+'\n')
    def observe():
        nonlocal last
        try:s=crash.compact(crash.snapshot(prefix,install))
        except (OSError,process.Unknown) as e:s={'observation_error':type(e).__name__}
        key=(phase,s)
        if key!=last:
            req(len(row['observations'])<1024,'observation cap')
            row['observations'].append(dict(elapsed=round(time.monotonic()-start,3),phase=phase,**s));last=key;save()
        return s
    def crash_marker():
        hits=[]
        for path in sorted(out.glob('*.log')):
            req(path.is_file() and not path.is_symlink() and path.stat().st_size<=LOG_CAP,'unsafe or oversized log')
            if history.CRASH.encode() in path.read_bytes():hits.append(path.name)
        row['crash_logs']=hits;row['source_sigsegv_message']=bool(hits)
        return bool(hits)
    def client(label,args,timeout,debug=False):
        nonlocal phase
        phase=label;observe();log=out/(label+'.log')
        item=dict(label=label,started_elapsed=round(time.monotonic()-start,3));row['commands'].append(item)
        client_env=dict(env)
        if debug:client_env['WINEDEBUG']='-all,+pid,+system,+x11drv'
        with log.open('xb') as f:
            p=sp.Popen([str(install/'bin/wine'),*map(str,args)],env=client_env,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT)
            item['pid']=p.pid;deadline=time.monotonic()+timeout
            try:
                while p.poll() is None:
                    observe()
                    req(log.stat().st_size<=LOG_CAP and time.monotonic()<deadline,'client timeout/log cap '+label)
                    time.sleep(.1)
                item['rc']=p.returncode;item['ended_elapsed']=round(time.monotonic()-start,3);observe();save()
            except BaseException:
                if p.poll() is None:
                    p.terminate()
                    try:p.wait(timeout=2)
                    except sp.TimeoutExpired:p.kill();p.wait(timeout=5)
                item['rc']=p.returncode;item['aborted']=True;save();raise
        req(not crash_marker(),'source SIGSEGV message observed')
        req(item['rc']==0,'client failed '+label)
        return log.read_bytes()
    def topology(label):
        output=sp.run(['xrandr','--current'],env=env,stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.PIPE,timeout=15,check=True)
        req(len(output.stdout)<=65536 and not output.stderr,'host topology receipt')
        (out/(label+'.log')).write_bytes(output.stdout)
        return mode_oracle.topology(output.stdout)
    try:
        row['archive_inner']=mode_archive.extract(archive,pin,install,case);save()
        req(not prefix.exists(),'not fresh Wine prefix')
        row['staged_loader_sha']=mode_archive.sha(install/'bin/wine')
        row['staged_server_sha']=mode_archive.sha(install/'bin/wineserver')
        host=topology('host-before')
        version=client('version',['--version'],15)
        req(version.strip()==b'wine-12.0-rc1' and not prefix.exists(),'version/initial prefix')
        start=time.monotonic();client('boot',['wineboot.exe','--init'],180)
        for abi in (32,64):
            raw=client(f'mode-{abi}',[probes/f'mode-{abi}.exe'],120,True)
            receipt=mode_oracle.probe(raw,abi,role)
            row['mode_receipts'].append(receipt);save()
            req(topology(f'host-after-{abi}')==host,'host topology changed')
        # No new Wine client, no RegFlushKey and no arbitrary sleep. The
        # Current/Registry records tested above are volatile; persistence here
        # is independently established for the real three durable hives only.
        phase='passive-after-mode-restore';boundary=time.monotonic();observe()
        status=passive.observe(row,start,boundary,observe,lambda:passive.durable_hives(prefix),crash_marker,save)
        row['durable_status']=status;req(status in ('VALID_HIVES_WHILE_HELD','NATURAL_FREE_VALID_HIVES'),'durable prefix not proven')
        proof=passive.durable_hives(prefix);req(passive.valid(proof),'hive proof changed')
        for name in history.HIVES:
            raw=crash.OLD['safe_read'](prefix,name)
            req(hashlib.sha256(raw).hexdigest()==proof[name]['sha256'],'raw hive changed')
            parsed=crash.OLD['registry'](raw,'hive')
            req('#arch=win64' in parsed['metadata'],'hive architecture')
            (out/name).write_bytes(raw)
        req(passive.durable_hives(prefix)==proof,'hives changed during audit')
        row['durable_hives']=proof;row['status']='ROUTES_AND_DURABLE_HIVES_PROVEN';save()
    except Exception as e:
        row['failure']=str(e)
        try:
            if crash_marker():row['status']='SOURCE_SIGSEGV_MESSAGE_OBSERVED'
        except Exception as err:row['log_evidence_failure']=str(err)
    finally:
        try:
            if prefix.exists() or prefix.is_symlink():
                crash.cleanup(prefix,install,env,row)
                first=crash.snapshot(prefix,install);time.sleep(.2);second=crash.snapshot(prefix,install)
                clean=process.quiescent(first,first['identity']) and process.quiescent(second,first['identity'])
                row['forced_cleanup']='forced_cleanup_kill_rc' in row
            else:clean=True
        except Exception as e:row['cleanup_failure']=str(e)
        row['cleanup_proven']=clean
        try:
            if crash_marker():row['status']='SOURCE_SIGSEGV_MESSAGE_OBSERVED'
        except Exception as e:row['log_evidence_failure']=str(e);row['status']='NOT_PROVEN'
        save()
        if clean:shutil.rmtree(case)
    return row
def main():
    req(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_ACTIONS')=='true','hosted only')
    req({l.split(':')[0].strip() for l in Path('/proc/net/dev').read_text().splitlines()[2:]}=={'lo'},'private network')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    args=list(map(Path,sys.argv[1:]));req(len(args)==5,'pins downloads work evidence probes')
    pinpath,downloads,work,out,probes=args
    req(all(x.is_dir() and not x.is_symlink() and x.resolve()==x for x in (downloads,work,out,probes)),'unsafe roots')
    req(all(a not in b.parents and a!=b for a in (downloads,work,out,probes) for b in (downloads,work,out,probes) if a!=b),'overlap')
    req(len({downloads,work,out,probes})==4,'overlap')
    pins=mode_archive.read_pins(pinpath);rows=[]
    for role in ('baseline','candidate'):
        p=pins[role];rows.append(run_case(role,p,downloads/(role+'-package.zip'),work/'case',out/role,probes))
        if not rows[-1]['cleanup_proven']:break
    status='NO_COMPLETE_RUNTIME_COMPARISON'
    if len(rows)==2 and all(r['status']=='ROUTES_AND_DURABLE_HIVES_PROVEN' and r['cleanup_proven'] and len(r['mode_receipts'])==2 for r in rows):
        status=('TARGETED_RUNTIME_RED_GREEN' if any(x['status']=='BASELINE_NONZERO_TAIL_OBSERVED' for x in rows[0]['mode_receipts'])
                else 'CANDIDATE_ROUTES_GREEN_BASELINE_NONZERO_NOT_REPRODUCED')
    summary=dict(status=status,roles=[dict(role=r['role'],status=r['status'],cleanup_proven=r['cleanup_proven'],mode_receipts=r['mode_receipts'],archive_inner=r.get('archive_inner')) for r in rows],
                 historical_red_retained=True,natural_shutdown_not_claimed=True,baseline_source_preimage_only=True)
    (out/'summary.json').write_text(json.dumps(summary,sort_keys=True)+'\n');print(json.dumps(summary,sort_keys=True))
    return 0 if status!='NO_COMPLETE_RUNTIME_COMPARISON' else 2
if __name__=='__main__':sys.exit(main())
