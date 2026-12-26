"""Stage 1 no-replay gate. Existing old motion and wire oracles are unchanged."""
import re,json
from motion_wire import wire_rows,require,DELTAS,ACTORS

def check_containment(key,delta,maps,desk,core,requests,before,after,receiver):
    _,tid=maps[0]
    require(not desk and not [r for r in requests if r['tid']==tid],
            ('desktop replay remains',key,requests))
    require(all(r['status']=='0' for r in requests),('hardware request failed',key,requests))
    if key=='NATIVE':
        require(not core and not requests,('native should have no peer or desktop server mouse request',requests))
        return
    require(len(core)==1 and core[0]['raw_frames']==[delta] and core[0]['flags']==2 and
            core[0]['raw_count']==1 and core[0]['input_flags']==0 and core[0]['win']==0 and
            core[0]['prev']==core[0]['new'] and core[0]['prev'] in (before,after),('core raw motion',core))
    legacy=[r for r in requests if r is not core[0]]
    require(len(legacy)==1 and legacy[0]['tid']==core[0]['tid'] and legacy[0]['win']==receiver and
            legacy[0]['flags']==2 and legacy[0]['input_flags']==0x8001 and legacy[0]['raw_count']==0 and
            legacy[0]['xy']==after and legacy[0]['prev']==before and legacy[0]['new']==after,
            ('authoritative legacy geometry',key,before,after,legacy))

def verify_stage1(apps,logs,monitors,sends,source,abi,host,motion):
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
        print('STAGE1_NO_DESKTOP_CURSOR_REPLAY',abi,key,flush=True)
        require(all(not samples[n][key+'_END'] for n in ACTORS),('late raw row',key))
        want={'sink':[(*delta,1,0)] if key!='NATIVE' else [],'default':[],'receiver':[(*delta,0,0)] if key!='NATIVE' else []}
        observed={n:samples[n][key] for n in ACTORS}
        results[key]=observed==want
        print(('NATIVE_RAW_UNSUPPORTED' if results[key] else 'NATIVE_RAW_UNEXPECTED') if key=='NATIVE' else ('STAGE1_FOREGROUND_PASS' if results[key] else 'STAGE1_FOREGROUND_FAIL'),abi,key,observed,flush=True)
    require(all(results.values()),('containment regression',results))
    print('STAGE1_CONTAINMENT_PASS',abi,flush=True)
    raise AssertionError('STAGE1_PRODUCT_RED: native external raw motion intentionally unsupported')


def selftest():
    a=(276,227);b=(299,238);d=(23,11);m=[('sink','00f8')]
    r={'tid':'014c','win':0,'xy':(0,0),'input_flags':0,'flags':2,'raw_count':1,'raw_frames':[d],'status':'0','prev':a,'new':a}
    l={'tid':'014c','win':65666,'xy':b,'input_flags':0x8001,'flags':2,'raw_count':0,'raw_frames':[],'status':'0','prev':a,'new':b}
    check_containment('WINE_A',d,m,[],[r],[r,l],a,b,65666)
    check_containment('NATIVE',d,m,[],[],[],a,b,65666)
    for args in ([r,l,dict(r,tid='00f8')],[r,l,dict(r)],[r,dict(l,new=(322,249))],[r,dict(l,prev=b)],[dict(r,raw_frames=[(0,0)]),l]):
        try:check_containment('WINE_A',d,m,[],[args[0]],args,a,b,65666)
        except AssertionError:pass
        else:raise AssertionError('unexpected regression accepted')
    try:check_containment('NATIVE',d,m,[],[],[r],a,b,65666)
    except AssertionError:pass
    else:raise AssertionError('native unexpected raw accepted')
    print('STAGE1_CONTAINMENT_SELFTEST_PASS 8 controls')
if __name__=='__main__':selftest()
