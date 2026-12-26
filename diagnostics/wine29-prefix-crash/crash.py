#!/usr/bin/env python3
"""One original boot per sealed archive, traced only for crash/lifetime; no registry mutation."""
import hashlib,json,os,resource,runpy,shutil,subprocess as sp,sys,time
from pathlib import Path
import history,process,trace
ROOT=Path(__file__).resolve().parents[2]
OLD=runpy.run_path(str(ROOT/'scripts/ci/compare-prefix.py'))
INSTALL=runpy.run_path(str(ROOT/'scripts/ci/compare-install.py'))

def req(ok,msg):
    if not ok:raise RuntimeError(msg)

def snapshot(prefix,install):return process.snapshot(prefix,install,os.getuid())

def compact(state):
    return dict(identity=state['identity'],lock=state['lock'],owner=state['owner'],
                servers=[r for r in state['active'] if r['role']=='server'],clients=sum(r['role']=='client' for r in state['active']),unknown=state['unknown'])

def hives(prefix):
    result={}
    for name in history.HIVES:
        p=prefix/name
        if not p.exists() and not p.is_symlink():result[name]={'present':False};continue
        req(p.is_file() and not p.is_symlink() and p.stat().st_size<=32_000_000,'unsafe hive')
        raw=p.read_bytes();result[name]=dict(present=True,sha256=hashlib.sha256(raw).hexdigest(),size=len(raw),
              header=raw.startswith(b'WINE REGISTRY Version 2\n'),win64=b'#arch=win64' in raw.splitlines())
    return result

def cleanup(prefix,install,env,report):
    before=snapshot(prefix,install);report['cleanup_before']=compact(before)
    req(process.safe_to_signal(before),'unknown server owner; no teardown signal')
    if before['active'] or before['lock']=='HELD':
        r=sp.run([install/'bin/wineserver','-k'],env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=20)
        report['forced_cleanup_kill_rc']=r.returncode;req(r.returncode in (0,1),'cleanup kill failed')
    r=sp.run([install/'bin/wineserver','-w'],env=env,stdin=sp.DEVNULL,stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=20)
    report['cleanup_wait_rc']=r.returncode;req(r.returncode==0,'cleanup wait failed')
    deadline=time.monotonic()+5; consecutive=0
    while time.monotonic()<deadline:
        state=snapshot(prefix,install);report['cleanup_after']=compact(state)
        if process.quiescent(state,before['identity']):consecutive+=1
        else:consecutive=0
        if consecutive>=2:return
        time.sleep(.2)
    raise RuntimeError('cleanup state not independently quiescent')

def run_case(z,pin,case,out,traced=True,pair_mode=False,passive_mode=False):
    req((traced or pair_mode or passive_mode) and not (passive_mode and (traced or pair_mode)),'invalid untraced diagnostic scope')
    case.mkdir(mode=0o700);out.mkdir(mode=0o700)
    install=case/'install';prefix=case/'prefix';home=case/'home';home.mkdir()
    for n in ('config','data','cache'):(home/n).mkdir()
    OLD['extract_verified'](z,pin,install,case)
    wine=install/'bin/wine';server=install/'bin/wineserver'
    req(wine.is_file() and server.is_file() and not prefix.exists(),'invalid fresh install/prefix')
    env={'PATH':'/usr/bin:/bin','HOME':str(home),'XDG_CONFIG_HOME':str(home/'config'),'XDG_DATA_HOME':str(home/'data'),
      'XDG_CACHE_HOME':str(home/'cache'),'DISPLAY':os.environ['DISPLAY'],'XAUTHORITY':os.environ['XAUTHORITY'],
      'WINEPREFIX':str(prefix),'WINEARCH':'win64','WINELOADER':str(wine),'WINESERVER':str(server),
      'WINEDLLOVERRIDES':'winemenubuilder.exe,mscoree,mshtml=d','WINEDEBUG':'-all','LC_ALL':'C','TZ':'UTC'}
    req(not any((case/n).exists() for n in ('client.pid','client.rc','boot.log')),'stale receipt')
    report=dict(arch='WOW64 win64 prefix, not native i386',source_merge=pin[0],source_run=pin[1],archive_sha256=pin[3],observations=[],status='NOT_PROVEN',
                traced=traced,pair_mode=pair_mode,passive_mode=passive_mode,prefix_path=str(prefix),environment_sha256=hashlib.sha256(json.dumps(env,sort_keys=True).encode()).hexdigest(),
                wine_sha256=OLD['sha'](wine),server_sha256=OLD['sha'](server),core_limit=list(resource.getrlimit(resource.RLIMIT_CORE)))
    proc=None;clean=False;start=time.monotonic();last=None
    def save(): (out/'result.json').write_text(json.dumps(report,sort_keys=True)+'\n')
    def observe():
        nonlocal last
        try:s=compact(snapshot(prefix,install))
        except (OSError,process.Unknown) as e:s={'observation_error':type(e).__name__}
        if s!=last:
            req(len(report['observations'])<512,'observation cap')
            report['observations'].append(dict(elapsed=round(time.monotonic()-start,3),wall_epoch=time.time(),**s));last=s;save()
        return s
    receipt=case/'client.rc';pidfile=case/'client.pid';boot=case/'boot.log'
    resolver=trace.staged_resolver(install,server)
    def boot_receipt(label):
        if boot.exists():
            with boot.open('rb') as f:raw=f.read(1024*1024+1)
            req(len(raw)<=1024*1024,'boot log cap')
            report[label]=dict(sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw),source_sigsegv_message=history.CRASH.encode() in raw,
                selected=[line for line in raw.decode(errors='replace').splitlines() if any(x in line for x in ('wineserver:', 'wineserver crashed','created the configuration directory','strace:'))][:40])
        report[label+'_hives']=hives(prefix);save()
    def parse_trace():
        receipt_data={}
        try:events=trace.read(case,receipt_data)
        except Exception as e:
            report['trace_receipt']=dict(receipt_data,reader_failure=str(e));save();raise
        observed={s['pid'] for row in report['observations'] for s in row.get('servers',[])}
        report['trace_receipt']=dict(receipt_data,**trace.diagnostic_receipt(events,resolver,report.get('direct_receipt',{}).get('pid'),observed))
        save();return events
    try:
        # The ordinary Wine client still creates the prefix and starts its
        # daemon; no foreground server, debug option, or explicit flush.
        # The wrapper's wait gives direct-client exit independently of strace,
        # which may keep running while the traced Wine daemon survives.
        shell='"$1" wineboot.exe --init & child=$!; printf "%s\\n" "$child" > "$2"; wait "$child"; rc=$?; printf "%s\\n" "$rc" > "$3.tmp"; mv -- "$3.tmp" "$3"; exit "$rc"'
        report['boot_wrapper_sha256']=hashlib.sha256(shell.encode()).hexdigest()
        observe()
        with boot.open('xb') as f:
            tracer=['strace','-ff','-ttt','-s','256','-e','trace=%process,kill,tgkill,tkill','-e','signal=SIGSEGV,SIGABRT,SIGTERM,SIGINT,SIGKILL',
                '-o',str(case/'trace')]
            wrapper=['/bin/bash','-c',shell,'boot-wrapper',str(wine),str(pidfile),str(receipt)]
            proc=sp.Popen((tracer if traced else [])+wrapper,env=env,stdin=sp.DEVNULL,stdout=f,stderr=sp.STDOUT)
            report['launcher_pid']=proc.pid
            deadline=start+180
            while not receipt.exists():
                observe()
                req(proc.poll() is None or receipt.exists(),'launcher exited before client receipt')
                req(time.monotonic()<deadline,'direct boot deadline')
                req(boot.stat().st_size<=1024*1024 and sum(p.stat().st_size for p in case.glob('trace.*'))<=trace.CAP,'live capture bound')
                time.sleep(.05)
            receipt_at=time.monotonic()
            report['direct_receipt']={'pid':int(pidfile.read_text()),'rc':int(receipt.read_text())};report['direct_elapsed_seconds']=round(receipt_at-start,3)
            observe();boot_receipt('boot_at_direct_exit')
        # The paired lanes have the exact same observation window and no trace
        # parsing until its boundary. Historical unpaired mode remains unchanged.
        if passive_mode:
            import passive
            report['direct_wrapper_terminal']=proc.wait(timeout=2)
            req(report['direct_wrapper_terminal']==report['direct_receipt']['rc']==0,'untraced direct boot failed')
            def read_crash():
                with boot.open('rb') as f:raw=f.read(1024*1024+1)
                req(len(raw)<=1024*1024,'boot log cap')
                return history.CRASH.encode() in raw
            report['status']=passive.observe(report,start,receipt_at,observe,lambda:passive.durable_hives(prefix),read_crash,save)
            boot_receipt('boot_before_cleanup')
            report['source_sigsegv_message']=report['boot_before_cleanup']['source_sigsegv_message']
            report['pre_cleanup_hives']=report['boot_before_cleanup_hives']
            if report['source_sigsegv_message'] and report['status']!='SOURCE_SIGSEGV_MESSAGE_OBSERVED':
                report['post_sample_status']=report['status'];report['status']='SOURCE_SIGSEGV_MESSAGE_OBSERVED'
        elif pair_mode:
            deadline=receipt_at+5
            while time.monotonic()<deadline:
                observe();time.sleep(min(.05,max(0,deadline-time.monotonic())))
            observe();report['post_direct_elapsed_seconds']=round(time.monotonic()-receipt_at,3)
            boot_receipt('boot_before_cleanup')
            report['source_sigsegv_message']=report['boot_before_cleanup']['source_sigsegv_message']
            report['pre_cleanup_hives']=report['boot_before_cleanup_hives']
            if traced:
                events=parse_trace()
                parsed=trace.classify(events,{str(server),str(server.resolve())},report['direct_receipt']['pid'],report['direct_receipt']['rc'],resolver)
                report['trace']=parsed
                matches=trace.owner_matches(parsed,report['observations'])
                report['independent_fault_owner_matches']=matches
                report['status']='SERVER_FAULT_PID_AND_LOCK_PROVEN' if matches and report['source_sigsegv_message'] and parsed['status']=='SERVER_FAULT_WITH_TERMINAL_SIGNAL' else 'SERVER_FAULT_NOT_FULLY_PROVEN'
            else:
                report['direct_wrapper_terminal']=proc.wait(timeout=2)
                req(report['direct_wrapper_terminal']==report['direct_receipt']['rc'],'untraced direct wrapper receipt mismatch')
                report['status']='UNTRACED_BOOT_OBSERVATION_COMPLETE'
        else:
            # No additional Wine client; inspect the first boot window only.
            # A short bound permits trace terminal publication, not timer comparison.
            deadline=time.monotonic()+5
            while True:
                observe();events=parse_trace()
                try:
                    parsed=trace.classify(events,{str(server),str(server.resolve())},report['direct_receipt']['pid'],report['direct_receipt']['rc'],resolver)
                    if parsed['faults'] or time.monotonic()>=deadline:break
                except RuntimeError as e:
                    report['trace_verdict_failure']=str(e);save()
                    if time.monotonic()>=deadline:raise
                time.sleep(.05)
            report.pop('trace_verdict_failure',None)
            report['trace']=parsed
            boot_receipt('boot_before_cleanup')
            report['source_sigsegv_message']=report['boot_before_cleanup']['source_sigsegv_message']
            report['pre_cleanup_hives']=report['boot_before_cleanup_hives']
            # Require an independently held lock and staged PID/starttime for at
            # least one kernel-faulting daemon, not merely its executable name.
            matches=trace.owner_matches(parsed,report['observations'])
            report['independent_fault_owner_matches']=matches
            report['status']='SERVER_FAULT_PID_AND_LOCK_PROVEN' if matches and report['source_sigsegv_message'] and parsed['status']=='SERVER_FAULT_WITH_TERMINAL_SIGNAL' else 'SERVER_FAULT_NOT_FULLY_PROVEN'
    except Exception as e:
        report['failure']=str(e)
        # v1 lost these witnesses when the predicate rejected a trace. Capture
        # before cleanup on every path; do not let the receipt repair the verdict.
        try:boot_receipt('boot_before_cleanup')
        except Exception as receipt_error:report['boot_receipt_failure']=str(receipt_error)
        if traced:
            try:parse_trace()
            except Exception as receipt_error:report['trace_receipt_failure']=str(receipt_error)
        save()
    finally:
        # Forced teardown is separate from the pre-cleanup crash witness.
        # Never signal an unverified prefix owner or classify it as natural exit.
        try:
            if prefix.exists():cleanup(prefix,install,env,report)
            clean=True
        except Exception as e:report['cleanup_failure']=str(e)
        if proc is not None:
            try:report['tracer_terminal']=proc.wait(timeout=20)
            except sp.TimeoutExpired:
                proc.terminate()
                try:report['tracer_terminal']=proc.wait(timeout=5)
                except sp.TimeoutExpired:proc.kill();report['tracer_terminal']=proc.wait(timeout=5)
        # Recheck after tracer terminal so a late child cannot hide behind
        # the earlier -w return. If the direct wrapper never published its
        # receipt, retain the case rather than assume it cannot start Wine.
        if proc is not None and not receipt.exists():clean=False
        try:
            final1=snapshot(prefix,install);time.sleep(.2);final2=snapshot(prefix,install)
            report['post_tracer_state']=[compact(final1),compact(final2)]
            clean=clean and process.quiescent(final1,final1['identity']) and process.quiescent(final2,final1['identity'])
        except Exception as e:
            clean=False;report['post_tracer_failure']=str(e)
        report['cleanup_proven']=clean;save()
    if clean:shutil.rmtree(case)
    return clean,report['status']=='SERVER_FAULT_PID_AND_LOCK_PROVEN'

def main():
    req(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_ACTIONS')=='true','hosted only')
    req({l.split(':')[0].strip() for l in Path('/proc/net/dev').read_text().splitlines()[2:]}=={'lo'},'private network required')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    old,new,historical,out,work=map(Path,sys.argv[1:]);req(out.is_dir() and work.is_dir() and not out.is_symlink() and not work.is_symlink(),'bad roots')
    req(out.resolve()!=work.resolve() and out.resolve() not in work.resolve().parents and work.resolve() not in out.resolve().parents,'overlap')
    (out/'historical-red.json').write_text(json.dumps(history.verify(historical),sort_keys=True)+'\n')
    results=[]
    for label,z,pin in zip(('old','new'),(old,new),INSTALL['PINS']):
        clean,proved=run_case(z,pin,work/'case',out/label);results.append(proved)
        if not clean:raise RuntimeError('unknown cleanup; retain case outside evidence and stop')
    print('DIAGNOSTIC_ONLY',results,flush=True)
    return 0 if all(results) else 2

if __name__=='__main__':sys.exit(main())
