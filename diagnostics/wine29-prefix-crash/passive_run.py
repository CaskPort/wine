#!/usr/bin/env python3
"""Single old overlay, untraced natural boot with passive durable hive witness."""
import hashlib,json,os,resource,sys,zipfile
from pathlib import Path
import history,pair
PAIR_SHA='3f6ddc79ed74f67dc5f067b6f0ba3b47d618e81caca0dcc50c4ab6472b30de58'

def prior_pair(p):
    pair.req(p.stat().st_size==8223 and hashlib.sha256(p.read_bytes()).hexdigest()==PAIR_SHA,'prior pair evidence seal')
    with zipfile.ZipFile(p) as z:
        raw=[json.loads(z.read(label+'/result.json')) for label in ('untraced','traced')]
        r=pair.compare(*raw)
        pair.req(json.loads(json.dumps(r))==json.loads(z.read('comparison.json')),'prior pair saved comparison differs from raw receipts')
        pair.req(r['status']=='OBSERVED_TRACE_TOGGLE_DIFFERENCE' and r['differences']==['hives_valid_at_direct_exit','hives_valid_before_cleanup'],'prior difference')
        a,b=r['lanes']['untraced'],r['lanes']['traced']
        pair.req(a['direct_elapsed_seconds']==11.928 and b['direct_elapsed_seconds']==50.964 and not a['source_sigsegv_message'] and not b['source_sigsegv_message'] and a['forced_cleanup'] and b['forced_cleanup'],'prior actual timing/crash/cleanup')
        pair.req(not a['hives_valid_before_cleanup'] and b['hives_valid_before_cleanup'],'prior hive contrast')
        return r

def summary(row):
    pair.req(row['passive_mode'] is True and row['traced'] is False and row['pair_mode'] is False,'wrong passive mode')
    pair.req(row['source_merge']==pair.OLD_MERGE and row['source_run']==pair.OLD_RUN and row['cleanup_proven'] is True,'wrong pin or cleanup')
    result=row.get('passive',{});first=result.get('first_valid');samples=result.get('samples',[])
    absent=[s for s in samples if not s['valid'] and (first is None or s['elapsed']<first['elapsed'])]
    return dict(status=row['status'],source_sigsegv_message=row.get('source_sigsegv_message'),direct_exit=row.get('direct_receipt',{}).get('rc'),direct_elapsed_seconds=row.get('direct_elapsed_seconds'),
                boot_owner=result.get('boot_owner'),first_lock_elapsed=result.get('first_lock_elapsed'),
                last_invalid_elapsed=absent[-1]['finished_elapsed'] if absent else None,
                first_valid_elapsed=first['elapsed'] if first else None,first_valid_finished_elapsed=first['finished_elapsed'] if first else None,
                first_valid_after_lock=first['after_first_lock'] if first else None,
                final=result.get('final'),forced_cleanup='forced_cleanup_kill_rc' in row,
                scope='one untraced passive observation; no explicit flush/client, timer-consistent latency only, no product fix or direct NtFlushKey causality')

def main():
    import crash
    pair.req(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and os.environ.get('GITHUB_ACTIONS')=='true','hosted only')
    pair.req({l.split(':')[0].strip() for l in Path('/proc/net/dev').read_text().splitlines()[2:]}=={'lo'},'private network required')
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    old,historical,prior,out,work=map(Path,sys.argv[1:]);pair.req(out.is_dir() and work.is_dir() and not out.is_symlink() and not work.is_symlink(),'bad roots')
    pair.req(out.resolve()!=work.resolve() and out.resolve() not in work.resolve().parents and work.resolve() not in out.resolve().parents,'overlapping roots')
    (out/'historical-red.json').write_text(json.dumps(history.verify(historical),sort_keys=True)+'\n')
    (out/'prior-pair.json').write_text(json.dumps(prior_pair(prior),sort_keys=True)+'\n')
    pin=crash.INSTALL['PINS'][0];pair.req(pin[0]==pair.OLD_MERGE and pin[1]==pair.OLD_RUN,'wrong old package')
    clean,_=crash.run_case(old,pin,work/'case',out/'passive',traced=False,passive_mode=True)
    pair.req(clean and not (work/'case').exists(),'unknown cleanup; case retained')
    row=json.loads((out/'passive/result.json').read_text());result=summary(row)
    (out/'observation.json').write_text(json.dumps(result,sort_keys=True)+'\n');print(json.dumps(result,sort_keys=True),flush=True)
    return 0 if result['status'] in ('VALID_HIVES_WHILE_HELD','NATURAL_FREE_VALID_HIVES') else 2

if __name__=='__main__':sys.exit(main())
