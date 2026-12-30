"""Strict named desktop lifetime receipts; no global server-idle inference."""
import re,struct
def req(ok,msg):
    if not ok:raise ValueError(msg)
def pe64_gui(raw):
    """Independent PE subsystem admission; a console probe is invalid."""
    req(isinstance(raw,bytes) and 64<=len(raw)<=8*1024*1024 and raw[:2]==b'MZ','invalid DOS header')
    pe=struct.unpack_from('<I',raw,0x3c)[0]
    req(64<=pe<=len(raw)-24 and raw[pe:pe+4]==b'PE\0\0','invalid PE header')
    machine=struct.unpack_from('<H',raw,pe+4)[0]
    optsize,characteristics=struct.unpack_from('<HH',raw,pe+20)
    req(machine==0x8664 and characteristics&2 and not characteristics&0x2000,'PE64 executable required')
    opt=pe+24
    req(70<=optsize<=len(raw)-opt and struct.unpack_from('<H',raw,opt)[0]==0x20b,'PE32+ optional header required')
    req(struct.unpack_from('<H',raw,opt+68)[0]==2,'GUI subsystem required (console would introduce another process)')
    return 2

MODES=('explicit2500','explicit0','default')
def receipt(raw,mode,name,done=False):
    req(len(raw)<=4096 and b'CHILD_FAIL' not in raw,'child report failure/cap')
    lines=raw.replace(b'\r\n',b'\n').decode('ascii').splitlines()
    req(len(lines)==(2 if done else 1),'report line count')
    x=lines[0].split()
    req(len(x)==9 and x[:3]==['DESKTOP_READY',mode,name] and all(v.isdecimal() for v in x[3:]),'ready shape')
    child,owner,d,w,delay,count=map(int,x[3:])
    req(child>0 and owner>0 and child!=owner and d>0 and w>0 and d!=w,'window or process identity')
    req(delay==(2500 if mode=='explicit2500' else 0),'delay mismatch')
    req(0<count<=512,'pre-enumeration child witness count')
    if done:
        z=lines[1].split()
        req(len(z)==3 and z[:2]==['DESKTOP_DONE',str(child)] and z[2].isdecimal() and 0<int(z[2])<=512,'normal child/late-enumeration receipt missing')
    return dict(child_win=child,owner_win=owner,desktop_window=d,child_window=w,delay=delay,enumerated_count=count,late_enumerated_count=int(z[2]) if done else None)

def mapping(events,win):
    rows=[x for x in events if x[0]=='map' and x[1]==win]
    req(len(rows)==1,'missing/ambiguous process mapping')
    _,_,tid,host=rows[0]
    req(tid>0 and host>0,'invalid map')
    return tid,host

def evidence(events,r,mode,owner_exited):
    ctid,ch=mapping(events,r['child_win']);otid,oh=mapping(events,r['owner_win'])
    req(ch==r['child_host'] and oh==r['owner_host'] and ch!=oh,'OS/Windows mapping mismatch')
    req(['self_exit',ctid,'ffffffff',0] in events,'child normal ExitProcess receipt absent')
    req(['died',r['child_win']] in events,'child server death absent')
    req(events.index(['self_exit',ctid,'ffffffff',0])<events.index(['died',r['child_win']]),'child exit/death order')
    sets=[x[2] for x in events if x[0]=='set_timeout' and x[1]==ctid]
    want=[] if mode=='default' else ['+2.5000000'] if mode=='explicit2500' else ['0']
    req(sets==want,'exact child setter witness mismatch')
    if owner_exited:
        req(['self_exit',otid,'ffffffff',0] in events and ['died',r['owner_win']] in events,'manager normal exit/death missing')
        req(events.index(['self_exit',ctid,'ffffffff',0])<events.index(['self_exit',otid,'ffffffff',0]),'manager exited before child normal exit')
        if mode!='explicit0':
            req(events.index(['died',r['child_win']])<events.index(['died',r['owner_win']]),'manager exited before child death')
        else:
            # Immediate server timeout can post WM_CLOSE after the child's
            # last Wine thread leaves but before its Unix PID disappears.
            # Keep both normal exit/death witnesses, require correct request
            # order, and allow only bounded host-side observation skew.
            req(not r.get('owner_exit_during_child_os_teardown') or r.get('child_done_before_owner_exit'),'immediate teardown ordering')
    else:
        req(['died',r['owner_win']] not in events,'held manager server death observed')

def verdict(mode,role,r,events):
    req(mode in MODES and role in ('baseline','candidate'),'invalid case')
    req(r['owner_alive_when_child_ready'] and r['child_alive_when_ready'] and r['same_owner_before_child_exit'] and
        r['same_server'] and r['child_exit_proven'] and not r['external_close_or_kill'],'missing process lifetime proof')
    req(0<r.get('enumerated_count',0)<=512 and 0<r.get('late_enumerated_count',0)<=512,'both exact window enumeration receipts required')
    owner_exited=r['owner_exit_elapsed'] is not None
    evidence(events,r,mode,owner_exited)
    if not owner_exited:
        req(r['owner_still_alive_at_bound'] and r['observed_after_child_exit']>=8,'held owner bound not proven')
        return 'BASELINE_DEFAULT_HELD_RED' if role=='baseline' and mode=='default' else 'OWNER_HELD_UNEXPECTED'
    req(r['owner_rc']==0,'manager command rc not zero')
    dt=r['owner_exit_elapsed']-r['child_exit_elapsed']
    low,high={'explicit0':(-.35,.70),'default':(.45,3.0),'explicit2500':(1.75,5.0)}[mode]
    req(low<=dt<=high,'manager exit outside requested time window')
    return 'BASELINE_DEFAULT_RED_NOT_REPRODUCED' if role=='baseline' and mode=='default' else 'EXPECTED_OWNER_EXIT'
