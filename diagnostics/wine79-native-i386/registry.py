"""Wait for real registry persistence, not a synthetic RegFlushKey or fixed sleep."""
import hashlib,json,stat,time
from pathlib import Path
HIVES=('system.reg','user.reg','userdef.reg')


def state(prefix):
    rows={}
    for name in HIVES:
        p=prefix/name
        try:st=p.lstat()
        except FileNotFoundError:
            rows[name]={'present':False};continue
        if not stat.S_ISREG(st.st_mode) or p.is_symlink() or p.resolve()!=p or st.st_size>32_000_000:
            raise RuntimeError('unsafe hive '+name)
        try:raw=p.read_bytes()
        except FileNotFoundError:
            rows[name]={'present':False};continue
        if len(raw)>32_000_000:raise RuntimeError('hive size exceeded')
        rows[name]=dict(present=True,header=raw.startswith(b'WINE REGISTRY Version 2\n'),
                        arch=b'#arch=win32' in raw.splitlines(),size=len(raw),sha256=hashlib.sha256(raw).hexdigest())
    return rows


def valid(rows):
    return all(rows[n].get('present') and rows[n].get('header') and rows[n].get('size',0)>0 for n in HIVES) and rows['system.reg'].get('arch') is True


def wait_hives(prefix,evidence,seconds=55,clock=time.monotonic,sleep=time.sleep):
    if not 0<seconds<=55:raise ValueError('wait bound')
    start=clock(); obs=[]; last=None
    def write():
        (evidence/'passive-registry.json').write_text(json.dumps(obs,sort_keys=True)+'\n')
    while True:
        row=state(prefix)
        now=clock()
        if row!=last:
            obs.append({'elapsed_seconds':round(now-start,3),'hives':row,'valid':valid(row)})
            last=row;write()
        if valid(row):
            print('NATIVE_PASSIVE_HIVES_VALID',round(now-start,3),flush=True)
            return
        if now>=start+seconds:
            obs.append({'elapsed_seconds':round(now-start,3),'status':'TIMEOUT'});write()
            raise RuntimeError('native registry persistence not observed')
        sleep(min(.2,start+seconds-now))
