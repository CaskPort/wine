"""Stage2b actual native raw delivery; preserve historical Stage1 containment oracle."""
import re,json
from motion_wire import wire_rows,require,DELTAS,ACTORS
from stage1_motion import check_containment
def verify_stage2b_motion(apps,logs,monitors,sends,source,abi,host,motion):
    require(set(apps)==set(ACTORS) and set(logs)==set(DELTAS) and set(monitors)==set(DELTAS),'all evidence keys')
    hwnds={};pids={};clean={};samples={};meta={}
    for name,body in apps.items():
        for field,table in (('HWND',hwnds),('PID',pids)):
            rows=re.findall(r'(?m)^'+field+r' (\d+)$',body)
            require(len(rows)==1 and int(rows[0])>0,('observer identity',name,field,rows))
            table[name]=int(rows[0])
        clean[name],samples[name]=motion.parse_motion_app(body)
    require(len(set(hwnds.values()))==len(set(pids.values()))==3,'distinct observer identities')
    for name in ACTORS:
        buttons,meta[name]=host.parse_app(clean[name],abi,name,hwnds,pids)
        require(all(v==[[],[],[]] for v in buttons.values()),('unexpected button/legacy',name,buttons))
    rows=sends.splitlines();require(len(rows)==3,'exact native stimulus count')
    results={}
    for i,(key,delta) in enumerate(DELTAS.items()):
        for phase in (key,key+'_END'):
            require(all(meta[n][phase]==meta['sink'][phase] for n in ACTORS),('host disagreement',phase))
        require(meta['sink'][key]==meta['sink'][key+'_END'],('host changed',key))
        require(meta['sink'][key][0]==('NATIVE_DESKTOP_HOST' if key=='NATIVE' else 'WINE_RECEIVER'),('host kind',key))
        m=monitors[key].splitlines()
        require(len(m)==2 and re.fullmatch(r'XI2_RAW_MOTION_READY 2 [1-9]\d*',m[0]),('monitor setup',key,m))
        v=m[1].split();require(len(v)==7 and v[0]=='RAW_MOTION' and int(v[2])==source and int(v[1])>0 and int(v[1])!=source,('XI2 identity',key,v))
        require(v[5].startswith('0=') and v[6].startswith('1=') and (float(v[5][2:]),float(v[6][2:]))==delta,('XI2 delta',key,v))
        v=rows[i].split();require(len(v)==8 and v[:2]==[key,'XTEST_RELATIVE_SENT'],('send identity',key,v))
        dx,dy,bx,by,ax,ay=map(int,v[2:])
        require((dx,dy)==delta and (ax-bx)*dx>0 and (ay-by)*dy>0,('pointer delta',key,v))
        maps,desk,core,requests,sends_debug=wire_rows(logs[key],delta)
        print('WIRE_PHASE '+str(abi)+' '+key+' '+json.dumps({'mapping':maps,'desktop':desk,'core':core,'requests':requests,'accumulator':sends_debug}),flush=True)
        check_containment(key,delta,maps,desk,core,requests,(bx,by),(ax,ay),hwnds['receiver'])
        print('STAGE2B_NO_DESKTOP_CURSOR_REPLAY',abi,key,flush=True)
        require(all(not samples[n][key+'_END'] for n in ACTORS),('late raw row',key))
        want={'sink':[(*delta,1,0)],'default':[],'receiver':[(*delta,0,0)] if key!='NATIVE' else []}
        observed={n:samples[n][key] for n in ACTORS}
        results[key]=observed==want
        print(('STAGE2B_NATIVE_RAW_PASS' if results[key] else 'STAGE2B_NATIVE_RAW_FAIL') if key=='NATIVE' else ('STAGE2B_FOREGROUND_PASS' if results[key] else 'STAGE2B_FOREGROUND_FAIL'),abi,key,observed,flush=True)
    require(all(results.values()),('containment regression',results))
    print('STAGE2B_MOTION_PASS',abi,flush=True)


