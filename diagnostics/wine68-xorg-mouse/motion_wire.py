"""Stage-bound exact X11 desktop/client server wire evidence, not a delivery workaround."""
import re,struct,json
DELTAS={'WINE_A':(23,11),'NATIVE':(-19,13),'WINE_B':(7,-21)}
ACTORS=('sink','default','receiver')
REQ=re.compile(r'^([0-9a-f]+): send_hardware_message\( win=([0-9a-f]+), input=\{type=MOUSE,x=(-?\d+),y=(-?\d+),data=([0-9a-f]+),flags=([0-9a-f]+),time=(\d+),info=([0-9a-f]+),raw_count=(\d+)\}, flags=([0-9a-f]+), extra=\{([0-9a-f,]*)\} \)$')
REP=re.compile(r'^([0-9a-f]+): send_hardware_message\(\) = (\S+) \{ wait=(-?\d+), prev_x=(-?\d+), prev_y=(-?\d+), new_x=(-?\d+), new_y=(-?\d+) \}$')
MAP=re.compile(r'^([0-9a-f]+):trace:cursor:map_raw_event_coords_to_input .* raw input (-?\d+),(-?\d+)$')
def require(ok,reason):
    if not ok:raise AssertionError(reason)
def wire_rows(logs,delta):
    maps=[];requests=[];sends=[]
    for origin,body in logs.items():
        pending={}
        for line in body.splitlines():
            m=MAP.fullmatch(line)
            if m and tuple(map(int,m.groups()[1:]))==delta:maps.append((origin,m[1]))
            if ':trace:win:send_mouse_motion ' in line or ':trace:win:accum_mouse_motion ' in line:sends.append((origin,line))
            if ': send_hardware_message( win=' in line and 'type=MOUSE' in line:
                m=REQ.fullmatch(line)
                require(m is not None,('unparsed mouse request',origin,line))
                tid,win,x,y,data,inp,t,info,count,flags,extra=m.groups()
                raw=bytes.fromhex(extra.replace(',',' '));count=int(count)
                require(len(raw)==8*count,('raw frame byte count',line))
                frames=[tuple(v) for v in struct.iter_unpack('<ii',raw)]
                item={'origin':origin,'tid':tid,'win':int(win,16),'xy':(int(x),int(y)),
                      'input_flags':int(inp,16),'flags':int(flags,16),'data':int(data,16),
                      'time':int(t),'raw_count':count,'raw_frames':frames}
                require(tid not in pending,('multiple pending requests',origin,tid))
                pending[tid]=item
            elif ': send_hardware_message() = ' in line:
                m=REP.fullmatch(line)
                require(m is not None,('unparsed hardware reply',origin,line))
                if m[1] not in pending:continue # keyboard or other input types
                item=pending.pop(m[1]);item['status']=m[2];item['prev']=(int(m[4]),int(m[5]))
                item['new']=(int(m[6]),int(m[7]));requests.append(item)
        require(not pending,('missing exact hardware reply',origin,pending))
    require(len(maps)==1,('need one exact desktop mapping tid',delta,maps))
    origin,tid=maps[0]
    desktop=[r for r in requests if r['tid']==tid and r['win']==0 and r['xy']==delta and r['input_flags']&1]
    core=[r for r in requests if r['tid']!=tid and delta in r['raw_frames']]
    return maps,desktop,core,requests,sends

def verify_wire(apps,logs,monitors,sends,source,abi,host,motion):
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
        # Observation must include the desktop raw path request, not merely the same old observer red.
        require(len(desk)==1,('no unique desktop send',key,desk))
        require(all(r['status']=='0' for r in desk+core),('hardware request failed',key,desk,core))
        d=desk[0]
        lost=(d['flags']==2 and d['raw_count']==0 and d['input_flags']==1 and d['data']==0)
        print('WIRE_DESKTOP_FLAG_LOSS_OBSERVED' if lost else 'WIRE_DESKTOP_OTHER_TRANSPORT',abi,key,d,flush=True)
        print('WIRE_CORE_RAW_FRAMES',abi,key,core,flush=True)
        require(all(not samples[n][key+'_END'] for n in ACTORS),('late raw row',key))
        want={'sink':[(*delta,1,0)],'default':[],'receiver':[(*delta,0,0)] if key!='NATIVE' else []}
        observed={n:samples[n][key] for n in ACTORS}
        results[key]=observed==want
        print('WIRE_DELIVERY_PASS' if results[key] else 'WIRE_DELIVERY_FAIL',abi,key,observed,flush=True)
    print('WIRE_TRACE_CAPTURED',abi,flush=True)
    require(all(results.values()),('relative motion still red',results))

def selftest():
    raw=struct.pack('<ii',23,11).hex(',')
    req='00f0: send_hardware_message( win=00000000, input={type=MOUSE,x=23,y=11,data=00000000,flags=00000001,time=100,info=00000000,raw_count=0}, flags=00000002, extra={} )'
    rep='00f0: send_hardware_message() = 0 { wait=0, prev_x=100, prev_y=100, new_x=123, new_y=111 }'
    mp='00f0:trace:cursor:map_raw_event_coords_to_input event 23.000000,11.000000 raw value 23.000000,11.000000, raw input 23,11'
    cor=req.replace('00f0','0100').replace('win=00000000','win=00010082').replace('raw_count=0','raw_count=1').replace('extra={}','extra={'+raw+'}').replace('x=23,y=11','x=123,y=111')
    a=mp+'\n'+req+'\n'+rep+'\n'+cor+'\n'+rep.replace('00f0','0100')
    maps,desk,core,_,_=wire_rows({'sink':a},(23,11))
    require(maps==[('sink','00f0')] and len(desk)==len(core)==1 and desk[0]['flags']==2 and not desk[0]['raw_frames'] and core[0]['raw_frames']==[(23,11)],'expected independent wires')
    for bad in (a.replace('raw_count=1','raw_count=2'),a.replace(rep,'',1),a.replace(mp,'',1),a+'\n'+mp,a.replace('flags=00000002','flags=X')):
        try:wire_rows({'sink':bad},(23,11))
        except AssertionError:pass
        else:raise AssertionError('bad trace accepted')
    print('MOTION_WIRE_SELFTEST_PASS 6 controls')
if __name__=='__main__':selftest()
