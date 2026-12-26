#!/usr/bin/env python3
"""Exact one-overlay paired untraced/traced boot; observed distinction only."""
import hashlib,json,os,resource,sys,zipfile
from pathlib import Path
import history

V2_SHA='5429585714120e01129c0ec237fa0b945e9750398e168e4fd240de2d87822d3a'
OLD_MERGE='4656c10125e51322945ac11eee74bf42f91806e8'
OLD_RUN='51321214284'
def req(ok,msg):
    if not ok:raise RuntimeError(msg)

def historical_v2(p):
    req(p.stat().st_size==7043 and hashlib.sha256(p.read_bytes()).hexdigest()==V2_SHA,'prior v2 artifact seal')
    with zipfile.ZipFile(p) as z:
        out={}
        for name,pid in (('old',3118),('new',3312)):
            row=json.loads(z.read(name+'/result.json'))
            req(row['status']=='SERVER_FAULT_NOT_FULLY_PROVEN' and row['direct_receipt']['rc']==0 and not row['source_sigsegv_message'],'prior v2 verdict')
            req(all(row['pre_cleanup_hives'][n].get('present') and row['pre_cleanup_hives'][n].get('header') and row['pre_cleanup_hives'][n].get('win64') for n in history.HIVES),'prior valid hives')
            req(row['cleanup_before']['owner']==pid and row['cleanup_before']['lock']=='HELD' and row['forced_cleanup_kill_rc']==0 and row['cleanup_proven'],'prior actual forced cleanup')
            req(any(e['event']=='spawn' and e['value']['child']==pid for e in row['trace']['events']) and not row['trace']['faults'],'prior trace scope')
            out[name]=dict(status=row['status'],source_sigsegv_message=False,pre_cleanup_hives_valid=True,owner=pid,forced_cleanup=True)
        return out

def valid_hives(row):
    return all(row[n].get('present') and row[n].get('header') and row[n].get('win64') for n in history.HIVES)

def mode_identity(row,traced):
    req(row['traced'] is traced and row['pair_mode'] is True and row['cleanup_proven'] is True and 'failure' not in row,'incomplete paired lane')
    req(row['source_merge']==OLD_MERGE and row['source_run']==OLD_RUN and row['core_limit']==[0,0],'wrong exact overlay or core policy')
    req(5<=row['post_direct_elapsed_seconds']<=6 and row['direct_elapsed_seconds']<=180,'unequal/unbounded observation')
    expected=row['launcher_pid'] if traced else 0
    held=[]
    for obs in row['observations']:
        for srv in obs.get('servers',[]):
            req(srv['staged'] and srv['tracer_pid']==expected,'wrong kernel TracerPid or staged identity')
            if obs.get('lock')=='HELD' and obs.get('owner')==srv['pid'] and not obs.get('unknown'):
                held.append((srv['pid'],srv['start']))
    req(held,'no independent staged held lock with mode identity')
    if traced:
        tr=row['trace'];req(tr['direct_client_pid']==row['direct_receipt']['pid'] and tr['direct_client_exit']==row['direct_receipt']['rc'],'traced direct receipt mismatch')
        known={e['pid'] for e in tr['events'] if e['event']=='exec'}|{e['value']['child'] for e in tr['events'] if e['event']=='spawn'}
        req(all(pid in known for pid,_ in held),'traced lock owner not in exact staged server trace')
        req(row['trace_receipt']['verified_exec_count']>0,'no verified traced server exec')
    else:req(row['direct_wrapper_terminal']==row['direct_receipt']['rc'] and 'trace' not in row,'untraced direct receipt mismatch')
    return sorted(set(held))

def compare(untraced,traced):
    # Same archive and environment, even the absolute disposable case path,
    # loader/server bytes and wrapper. The only intentional toggle is strace.
    for key in ('arch','source_merge','source_run','archive_sha256','prefix_path','environment_sha256','wine_sha256','server_sha256','boot_wrapper_sha256','core_limit'):
        req(untraced[key]==traced[key],'paired observation mismatch '+key)
    rows={}
    for name,row,mode in (('untraced',untraced,False),('traced',traced,True)):
        held=mode_identity(row,mode)
        rows[name]=dict(source_sigsegv_message=row['source_sigsegv_message'],direct_exit=row['direct_receipt']['rc'],
                        direct_elapsed_seconds=row['direct_elapsed_seconds'],hives_valid_at_direct_exit=valid_hives(row['boot_at_direct_exit_hives']),
                        hives_valid_before_cleanup=valid_hives(row['pre_cleanup_hives']),observed_held_server_pid_start=held,
                        forced_cleanup='forced_cleanup_kill_rc' in row,trace_faults=row.get('trace',{}).get('faults'))
    fields=('source_sigsegv_message','direct_exit','hives_valid_at_direct_exit','hives_valid_before_cleanup')
    differences=[k for k in fields if rows['untraced'][k]!=rows['traced'][k]]
    return dict(status='OBSERVED_TRACE_TOGGLE_DIFFERENCE' if differences else 'SAME_OBSERVED_OUTCOME',differences=differences,lanes=rows,
                scope='single paired boot observation; no causal/statistical inference, no product fix, no native i386 claim')

def main():
    import crash
    req(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_ACTIONS')=='true','hosted only')
    req({l.split(':')[0].strip() for l in Path('/proc/net/dev').read_text().splitlines()[2:]}=={'lo'},'private network required')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    old,historical,v2,out,work=map(Path,sys.argv[1:]);req(out.is_dir() and work.is_dir() and not out.is_symlink() and not work.is_symlink(),'bad roots')
    req(out.resolve()!=work.resolve() and out.resolve() not in work.resolve().parents and work.resolve() not in out.resolve().parents,'overlapping roots')
    (out/'historical-red.json').write_text(json.dumps(history.verify(historical),sort_keys=True)+'\n')
    (out/'prior-v2.json').write_text(json.dumps(historical_v2(v2),sort_keys=True)+'\n')
    pin=crash.INSTALL['PINS'][0];req(pin[0]==OLD_MERGE and pin[1]==OLD_RUN,'wrong paired old archive')
    for label,mode in (('untraced',False),('traced',True)):
        clean,_=crash.run_case(old,pin,work/'case',out/label,traced=mode,pair_mode=True)
        req(clean and not (work/'case').exists(),'unknown paired cleanup; stop and retain case')
    rows=[json.loads((out/label/'result.json').read_text()) for label in ('untraced','traced')]
    result=compare(*rows)
    (out/'comparison.json').write_text(json.dumps(result,sort_keys=True)+'\n');print(json.dumps(result,sort_keys=True),flush=True)

if __name__=='__main__':main()
