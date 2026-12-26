"""Receipt-only classification and comparison scope; no process or file mutation."""
import hashlib,json,zipfile
from pathlib import Path
import passive,passive_run,history
SESSION_END_ARGS=('wineboot.exe','--end-session','--shutdown')
PRIOR_SHA='77073e1d1944b31d11b1a2df6842aa583b37acee8ab414d29b0ce214ffcce6d4'

def req(ok,m):
    if not ok:raise RuntimeError(m)

def verify_passive(row):
    p=row['passive'];owner,first=passive.initial_owner(row['observations'])
    req(owner==p['boot_owner'] and first==p['first_lock_elapsed'],'passive owner receipt')
    samples=p['samples'];req(len(samples)>=2 and p['final']==samples[-1],'passive final sample')
    previous=None;first_valid=None
    for s in samples:
        req(not s['source_sigsegv_message'] and passive.held_identity(s['process'])==owner,'passive crash/replaced owner')
        req(s['valid']==passive.valid(s['hives']),'passive hive predicate')
        req(s['finished_elapsed']>=s['elapsed'] and (previous is None or s['elapsed']>=previous['finished_elapsed']-.001),'sample chronology')
        if s['valid'] and previous is not None and previous['valid'] and previous['hives']==s['hives']:
            req(s==samples[-1],'continued after stable publication')
            first_valid=previous
        previous=s
    req(p['status']==row['status']=='VALID_HIVES_WHILE_HELD' and first_valid==p['first_valid'] and not row['source_sigsegv_message'],'passive status / first valid')
    req(row.get('explicit_flush',False) is False and row['traced'] is False and row['passive_mode'] is True and row['direct_receipt']['rc']==0 and row['cleanup_proven'],'passive lane scope')
    return passive_run.summary(row)

def prior_passive(path):
    req(path.stat().st_size==10240 and hashlib.sha256(path.read_bytes()).hexdigest()==PRIOR_SHA,'prior passive seal')
    with zipfile.ZipFile(path) as z:
        row=json.loads(z.read('passive/result.json'));r=verify_passive(row)
        req(r==json.loads(z.read('observation.json')),'prior passive summary differs from raw')
        req(r['boot_owner']['pid']==3464 and r['boot_owner']['start']=='44188' and r['first_lock_elapsed']==.062 and r['direct_elapsed_seconds']==8.724 and r['last_invalid_elapsed']==32.106 and r['first_valid_elapsed']==32.307 and r['final']['elapsed']==32.521,'prior timing exact')
        return row,r

def shutdown_state(owner,state,hives,crash,deadline=False):
    if crash:return 'SOURCE_SIGSEGV_MESSAGE_OBSERVED'
    held=passive.held_identity(state)
    if held is not None and held!=owner:return 'SERVER_IDENTITY_CHANGED'
    if passive.free(state,owner):return 'FREE_VALID' if passive.valid(hives) else 'FREE_MISSING'
    if held!=owner:return 'OWNER_NOT_PROVEN'
    if deadline:return 'HELD_VALID_AFTER_SESSION_END' if passive.valid(hives) else 'SHUTDOWN_WAIT_TIMEOUT_HIVES_INVALID'
    return 'WAITING_HELD'

NATURAL={'NATURAL_FREE_BEFORE_REQUEST','NATURAL_FREE_AFTER_SESSION_END'}
FORCED={'FORCED_AFTER_DURABLE_HELD'}

def route_scope(old,new):
    for row in (old,new):
        req(row.get('explicit_flush') is False,'explicit flush cannot enter current comparison')
        req(row.get('snapshot_quiescent') is True and row.get('snapshot_hives_valid') is True and row.get('cleanup_proven') is True,'missing independently quiescent valid snapshot')
        req(not row.get('source_sigsegv_message') and not row.get('failure'),'crash or failed lane')
        route=row.get('capture_route');req(route in NATURAL|FORCED,'unknown route')
        owner=row['passive']['boot_owner'];states=row.get('snapshot_state',[])
        req(len(states)==2 and all(passive.free(state,owner) for state in states) and passive.valid(row['final_hives']),'raw snapshot lock/hive proof')
        commands=row.get('commands',[]);labels=[r.get('label') for r in commands]
        want=['boot','probe-32','probe-64','HKLM','HKCU','HKU-default']+([] if route=='NATURAL_FREE_BEFORE_REQUEST' else ['session-end'])
        req(labels==want and all(r.get('rc')==0 for r in commands),'command path not exact/no-flush')
        if route in NATURAL:
            req(row.get('forced_cleanup') is False and row.get('natural_release') is True,'natural release not established')
            if route=='NATURAL_FREE_BEFORE_REQUEST':
                req(row.get('durable_gate_status')=='NATURAL_FREE_VALID_HIVES','wrong spontaneous durable gate')
            else:
                samples=row.get('shutdown_samples',[])
                req(row.get('durable_gate_status')=='VALID_HIVES_WHILE_HELD' and len(samples)>=2 and all(s['status']=='FREE_VALID' and passive.free(s['process'],owner) and passive.valid(s['hives']) for s in samples[-2:]) and samples[-1]['hives']==samples[-2]['hives'],'raw natural release receipts')
        else:
            req(row.get('forced_cleanup') is True and row.get('natural_release') is False and row.get('forced_cleanup_kill_rc') in (0,1),'forced route not established')
            samples=row.get('shutdown_samples',[])
            req(row.get('durable_gate_status')=='VALID_HIVES_WHILE_HELD' and samples and samples[-1]['status']=='HELD_VALID_AFTER_SESSION_END' and passive.held_identity(samples[-1]['process'])==owner and passive.valid(samples[-1]['hives']) and passive.valid(row['pre_forced_hives']),'raw held durable receipts')
    left,right=old['capture_route'],new['capture_route']
    if left==right and left in NATURAL:return 'NATURAL_RELEASE_REPORT_ONLY'
    if left==right and left in FORCED:return 'FORCED_AFTER_DURABLE_REPORT_ONLY_NOT_NATURAL'
    return 'MIXED_ROUTES_NOT_COMPARED'
