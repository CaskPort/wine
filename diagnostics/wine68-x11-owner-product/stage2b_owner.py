"""Stage2b owner delivery wire paired to exact physical and observer evidence."""
import json,re
from motion_wire import wire_rows,DELTAS,ACTORS,require
REQ=re.compile(r'^([0-9a-f]+): (x11_raw_motion_(?:peer|owner_publish|owner_deliver|owner))\( (.*?) \)$')
REP=re.compile(r'^([0-9a-f]+): (x11_raw_motion_(?:peer|owner_publish|owner_deliver|owner))\(\) = (\S+) \{ (.*?) \}$')
def fields(body):
    out={}
    for item in body.split(', '):
        key,val=item.split('=',1)
        require(key not in out,('duplicate trace field',item))
        out[key]=int(val,10 if key in ('dx','dy') else 16)
    return out
SCHEMA={
'x11_raw_motion_peer':('reserve lease','lease accepted'),
'x11_raw_motion_owner_publish':('hwnd nonce_hi nonce_lo root proof master xi_major xi_minor relative_xy','generation epoch accepted armed'),
'x11_raw_motion_owner':('hwnd generation epoch operation master fence processed','generation epoch accepted armed'),
'x11_raw_motion_owner_deliver':('hwnd generation epoch sample master serial processed dx dy time','accepted')}
def exact_fields(n,b,side):
    value=fields(b)
    require(set(value)==set(SCHEMA[n][side].split()),('production wire field mismatch',n,side,value))
    return value
def parse(body,partial=False,window=False):
    rows=[];pending={}
    for line in body.splitlines(keepends=True):
        if not line.endswith('\n') and partial:continue
        line=line.rstrip('\r\n')
        if not re.match(r'^[0-9a-f]+: x11_raw_motion_',line):continue
        m=REQ.fullmatch(line)
        if m:
            tid=int(m[1],16);require(tid not in pending,('concurrent request',line))
            pending[tid]=(m[2],exact_fields(m[2],m[3],0));continue
        m=REP.fullmatch(line);require(m is not None,('unparsed server owner trace',line))
        tid=int(m[1],16)
        if window and tid not in pending:
            exact_fields(m[2],m[4],1)
            continue # request preceded the phase slice
        require(tid in pending,('reply without request',line))
        n,req=pending.pop(tid);require(n==m[2],('request/reply name mismatch',line))
        rows.append({'tid':tid,'name':n,'request':req,'status':m[3],'reply':exact_fields(n,m[4],1)})
    if window:
        require(all(n=='x11_raw_motion_owner' and q['operation']==1 for n,q in pending.values()),('unfinished non-query phase request',pending))
    elif not partial:require(not pending,('unfinished server owner request',pending))
    return rows
def accepted(row):return row['status']=='0' and row['reply']['accepted']==1
def active_peers(rows):
    peers={}
    for r in rows:
        if r['name']!='x11_raw_motion_peer' or not accepted(r):continue
        tid=r['tid'];q=r['request'];a=r['reply']
        if q['reserve']==1:
            require(a['lease']>0 and (tid not in peers or peers[tid]==a['lease']),('peer reservation',r,peers))
            peers[tid]=a['lease']
        else:
            require(q['reserve']==0 and peers.get(tid)==q['lease'],('peer release identity',r,peers))
            del peers[tid]
    return peers
def ready(rows,first,phase,tid,receiver_tid):
    peers=active_peers(rows)
    if phase!='NATIVE':
        if tid not in peers:return None
        return {'peer_tid':tid,'lease':peers[tid]}
    require(receiver_tid is not None,'missing prior Wine owner')
    if receiver_tid in peers:return None
    if not any(r['name']=='x11_raw_motion_peer' and r['tid']==receiver_tid and not r['request']['reserve']
               and accepted(r) for r in rows[first:]):return None
    arms=[r for r in rows[first:] if r['name']=='x11_raw_motion_owner' and r['tid']==tid
          and r['request']['operation']==2 and accepted(r) and r['reply']['armed']==1]
    if not arms:return None
    arm=arms[-1];q=arm['request'];a=arm['reply']
    require(q['generation']==a['generation'] and q['epoch']==a['epoch'],('arm exact generation/epoch',arm))
    publishes=[r for r in rows if r['name']=='x11_raw_motion_owner_publish' and r['tid']==tid and accepted(r)
               and r['reply']['generation']==a['generation']]
    require(len(publishes)==1,('unique published owner generation',arm,publishes))
    pub=publishes[0]['request']
    require(pub['hwnd']==q['hwnd'] and pub['master']==q['master'] and pub['relative_xy']==1 and
            pub['xi_major']==2 and pub['xi_minor']>=1 and pub['root'] and pub['proof'] and pub['root']!=pub['proof'] and
            (pub['nonce_hi'] or pub['nonce_lo']),('published capability identity',pub,arm))
    # Publish proof nonce is not a credential but omit it from summarized witness.
    return {'owner_tid':tid,'generation':a['generation'],'epoch':a['epoch'],'fence':q['fence'],
            'hwnd':q['hwnd'],'master':q['master'],'receiver_released':receiver_tid}
def verify_stage2b(slices,states,abi):
    require(set(slices)==set(DELTAS) and set(states)==set(DELTAS) and all(isinstance(x,dict) for x in states.values()),'three actual owner readiness witnesses')
    for key,delta in DELTAS.items():
        maps,desk,core,requests,_=wire_rows(slices[key],delta)
        tid=int(maps[0][1],16)
        # Server trace originates from the sink-started wineserver. Parse each
        # independent stream and require unique complete TEST for native.
        rows=[]
        for stream in slices[key].values():rows+=parse(stream,window=True)
        deliveries=[r for r in rows if r['name']=='x11_raw_motion_owner_deliver']
        passed=[r for r in deliveries if accepted(r)]
        if key!='NATIVE':
            require(len(core)==1 and int(core[0]['tid'],16)==states[key]['peer_tid'],
                    ('peer lease not actual core sender',key,core,states[key]))
            require(not passed,('accepted owner duplicates peer',key,passed))
            print('STAGE2B_PEER_OWNERSHIP_PASS',abi,key,states[key],flush=True)
            continue
        state=states[key];require(tid==state['owner_tid'],('mapped desktop thread differs from owner',tid,state))
        require(len(deliveries)==len(passed)==1,('exact one native owner delivery',deliveries))
        q=passed[0]['request'];a=passed[0]['reply']
        require(passed[0]['tid']==tid and (q['dx'],q['dy'])==delta and
                all(q[k]==state[k] for k in ('generation','epoch','hwnd','master')) and
                q['sample']>0,
                ('native delivery admitted for exact owner; observer must separately prove target',passed,state))
        span=(q['processed']-state['fence'])&0xffffffff;offset=(q['serial']-state['fence'])&0xffffffff
        require(offset<=span<=0x100000,('native delivery serial outside fence',q))
        print('STAGE2B_OWNER_DELIVERY_WIRE_PASS',abi,key,state,q,flush=True)
    print('STAGE2B_OWNER_WIRE_PASS',abi,flush=True)
def selftest():
    # Generated trace schema exact request/reply pairs, generation and epoch,
    # using synthetic rows only (no claim of Wine runtime).
    a='0010: x11_raw_motion_peer( reserve=00000001, lease=00000000 )\n0010: x11_raw_motion_peer() = 0 { lease=00000007, accepted=00000001 }\n'
    b='0010: x11_raw_motion_peer( reserve=00000000, lease=00000007 )\n0010: x11_raw_motion_peer() = 0 { lease=00000000, accepted=00000001 }\n'
    pub='000a: x11_raw_motion_owner_publish( hwnd=00010020, nonce_hi=00000001, nonce_lo=00000002, root=00000064, proof=00000065, master=00000002, xi_major=00000002, xi_minor=00000002, relative_xy=00000001 )\n000a: x11_raw_motion_owner_publish() = 0 { generation=0000000a, epoch=00000001, accepted=00000001, armed=00000000 }\n'
    arm='000a: x11_raw_motion_owner( hwnd=00010020, generation=0000000a, epoch=00000003, operation=00000002, master=00000002, fence=00000064, processed=00000064 )\n000a: x11_raw_motion_owner() = 0 { generation=0000000a, epoch=00000003, accepted=00000001, armed=00000001 }\n'
    require(active_peers(parse(pub+a))=={16:7},'active peer')
    require(ready(parse(pub+a),1,'WINE_A',16,None)=={'peer_tid':16,'lease':7},'Wine active lease')
    require(ready(parse(pub+a),1,'NATIVE',10,16) is None,'peer still selected')
    require(ready(parse(pub+a+b),2,'NATIVE',10,16) is None,'no fence yet')
    require(ready(parse(pub+a+b+arm),2,'NATIVE',10,16)['fence']==100,'new verified fence')
    require(ready(parse(pub+a+b+arm),4,'NATIVE',10,16) is None,'stale prior fence')
    for wrong in (pub+a+b+arm.replace('generation=0000000a','generation=0000000b',1+0),a+b.replace('lease=00000007','lease=00000009',1),a.splitlines()[1]+'\n'):
        try:
            r=parse(wrong);active_peers(r);ready(r,0,'NATIVE',10,16)
        except AssertionError:pass
        else:raise AssertionError('invalid owner/peer trace accepted')
    deliver='000a: x11_raw_motion_owner_deliver( hwnd=00010020, generation=0000000a, epoch=00000003, sample=00000001, master=00000002, serial=00000065, processed=00000066, dx=-19, dy=13, time=00000555 )\n000a: x11_raw_motion_owner_deliver() = 0 { accepted=00000001 }\n'
    row=parse(deliver)[0]
    require(accepted(row) and row['request']['dx']==-19 and row['request']['sample']==1,'actual generated delivery syntax')
    require(not accepted(parse(deliver.replace('accepted=00000001','accepted=00000000'))[0]),'rejected delivery')
    for wrong in (arm.replace('processed=00000064','serial=00000000, processed=00000064'),
                  arm.replace('processed=00000064','processed=00000064, dx=0, dy=0'),
                  deliver.replace('accepted=00000001','accepted=00000001, selected=00000001'),
                  deliver.replace('sample=00000001, ',''), deliver.replace('time=00000555','other=00000555')):
        try:parse(wrong)
        except AssertionError:pass
        else:raise AssertionError('old or malformed product wire accepted')
    print('STAGE2B_WIRE_SELFTEST_PASS 16 controls')
if __name__=='__main__':selftest()
