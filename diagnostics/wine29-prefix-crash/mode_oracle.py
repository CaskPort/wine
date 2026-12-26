"""Strict evidence oracle; never infer a successful partial read from a zero tail alone."""
import re,struct
SIZE=148
USED=116
POS=4
FORM=30
DM_POSITION=0x20
DM_FORMNAME=0x10000
WIDTH,HEIGHT,DEPTH,FREQ=100,104,96,112

def req(ok,msg):
    if not ok:raise ValueError(msg)

def topology(raw):
    text=raw.decode('ascii',errors='strict')
    req(re.search(r'^Screen 0: .*current 1280 x 800,',text,re.M),'wrong Xvfb root dimensions')
    attached=re.findall(r'^([^\s]+) connected(?: primary)? (\d+)x(\d+)\+(-?\d+)\+(-?\d+)',text,re.M)
    req(len(attached)==1 and attached[0][1:]==('1280','800','0','0'),'one attached fixed host output required')
    return attached[0][0]

def vals(raw):
    req(len(raw)==SIZE,'raw size')
    return { 'fields':struct.unpack_from('<I',raw)[0],
             'position':list(struct.unpack_from('<ii',raw,POS)),
             **{k:struct.unpack_from('<I',raw,o)[0] for k,o in (('width',WIDTH),('height',HEIGHT),('depth',DEPTH),('frequency',FREQ))}}

def probe(raw,bits,role):
    req(bits in (32,64) and role in ('baseline','candidate'),'invalid lane')
    req(len(raw)<=8*1024**2,'log cap')
    text=raw.decode('utf-8',errors='strict').replace('\r\n','\n')
    req('PROBE_FAIL' not in text and 'wineserver crashed, please enable coredumps' not in text,'source or probe failure')
    lines=text.splitlines()
    receipt=[];trace={};pid=None;window=None
    for line in lines:
        if line.startswith('MODE_'):
            parts=line.split(' ')
            tag=parts[0]
            if tag=='MODE_PID':
                req(pid is None and len(parts)==3 and parts[1]==str(bits) and re.fullmatch('[0-9a-f]+',parts[2]) and int(parts[2],16)>0,'PID receipt')
                pid=int(parts[2],16);receipt.append(('pid',));continue
            req(pid is not None,'marker before PID')
            if tag=='MODE_TAG':
                req(len(parts)==4 and parts[2]==str(bits) and parts[3] in ('0','1','2'),'tag shape')
                phase,round=parts[1],int(parts[3]);receipt.append(('tag',phase,round))
                if phase=='REFRESH_BEGIN':
                    req(window is None and round in (1,2) and round not in trace,'duplicate/overlap refresh')
                    window=round;trace[round]=[]
                elif phase=='REFRESH_END':
                    req(window==round,'refresh end mismatch');window=None
                elif phase=='DONE':req(round==0 and window is None,'bad DONE')
                else:raise ValueError('unknown tag')
            elif tag=='MODE_RECORD':
                req(len(parts)==6 and parts[2]==str(bits) and parts[3] in ('0','1','2') and parts[4] in ('Current','Registry') and re.fullmatch('[0-9a-f]{296}',parts[5]),'record shape')
                receipt.append(('record',parts[1],int(parts[3]),parts[4],bytes.fromhex(parts[5])))
            elif tag=='MODE_DISPLAY':
                req(len(parts)==9 and parts[2]==str(bits) and all(re.fullmatch('-?[0-9]+',x) for x in parts[3:]),'display shape')
                receipt.append(('display',parts[1],tuple(map(int,parts[3:]))))
            else:raise ValueError('unknown MODE event')
        elif window is not None:
            m=re.match(r'^([0-9a-fA-F]+):([0-9a-fA-F]+):trace:(x11drv|system):([^ ]+) ',line)
            if m and int(m[1],16)==pid:
                if m.groups()[2:]==('x11drv','X11DRV_UpdateDisplayDevices'):trace[window].append('backend')
                elif m.groups()[2:]==('system','add_modes') and 'current ' in line and 'host_modes_count ' in line:trace[window].append('add_modes')
    req(window is None and pid is not None,'unfinished route witness')
    index=0
    def take(kind,*keys):
        nonlocal index
        req(index<len(receipt),'missing receipt '+kind)
        event=receipt[index];index+=1
        req(event[:1+len(keys)]==(kind,*keys),'unexpected receipt '+repr(event[:1+len(keys)]))
        return event[-1]
    take('pid')
    original=take('display','original')
    advertised_change=take('display','advertised_change')
    advertised_restore=take('display','advertised_restore')
    changed=take('display','changed')
    req(original[:3]==(1280,800,32) and original[3] in (0,60) and original[4:]==(0,0),'initial display mismatch')
    req(advertised_change==(800,600,32,60,0,0) and advertised_restore==(1280,800,32,60,0,0),'advertised fixture mode mismatch')
    req(changed==advertised_change,'public transition mismatch')
    results=[]
    for r in (1,2):
        before={k:take('record','before',r,k) for k in ('Current','Registry')}
        seed={k:take('record','seed',r,k) for k in ('Current','Registry')}
        take('tag','REFRESH_BEGIN',r);take('tag','REFRESH_END',r)
        actual={k:take('record','after',r,k) for k in ('Current','Registry')}
        req(take('display',f'refresh{r}')==changed,'public display not preserved after refresh')
        events=trace.get(r,[])
        req('backend' in events and 'add_modes' in events and events.index('backend')<events.index('add_modes'),'same-process actual backend/add_modes trace absent')
        for which,key in enumerate(('Current','Registry'),1):
            old=before[key];s=seed[key];new=actual[key];v=vals(old)
            req(v['fields']&DM_POSITION and not v['fields']&DM_FORMNAME,'unsafe marker field')
            marker=bytes((0xc1,bits,r,which));poison=bytes((0xa0+r+which,))*(SIZE-USED)
            req(old[FORM:FORM+4]!=marker,'marker already existed')
            expected=bytearray(old)
            expected[FORM:FORM+4]=marker;expected[USED:]=poison
            if which==2:struct.pack_into('<ii',expected,POS,17+r,23+r)
            req(s==expected,'seed changed unapproved fields or tail')
            # Current after public mode transition must retain the legitimate
            # active mode, not merely a test marker.
            if which==1:
                req((v['width'],v['height'],v['depth'],v['frequency'],*v['position'])==changed,'Current does not match public mode')
            valid=bytearray(s[:USED]);struct.pack_into('<ii',valid,POS,0,0)
            req(new[:USED]==valid,'lost selected successful-read marker or legitimate copied fields')
            req(new[USED:]!=poison,'unchanged seeded tail; not fresh serialization')
            zeros=not any(new[USED:])
            if role=='candidate':req(zeros,'candidate partial-read tail is nonzero')
            results.append(dict(round=r,key=key,tail_zero=zeros,nonzero_bytes=sum(x!=0 for x in new[USED:]),
                                display_values=vals(new),seed_marker=marker.hex(),actual_backend_trace=events))
    restored_display=take('display','restored')
    req(restored_display==advertised_restore or (original[3]==0 and restored_display==original),'public restoration missing')
    restored=vals(take('record','restored',0,'Current'))
    req((restored['width'],restored['height'],restored['depth'],restored['frequency'],*restored['position'])==restored_display,'restored raw Current mismatch')
    take('tag','DONE',0);req(index==len(receipt),'extra receipt events')
    return dict(bits=bits,role=role,pid=pid,rounds=results,original=original,advertised_change=advertised_change,advertised_restore=advertised_restore,changed=changed,restored=restored_display,
                status='CANDIDATE_PARTIAL_READ_TAIL_ZERO' if role=='candidate' else
                  'BASELINE_NONZERO_TAIL_OBSERVED' if any(not x['tail_zero'] for x in results) else 'BASELINE_NONZERO_TAIL_NOT_REPRODUCED')
