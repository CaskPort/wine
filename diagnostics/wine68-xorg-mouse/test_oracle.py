from oracle import verify,pairs
def fake(mode):
    lines=['REGISTER '+str(48 if mode=='nolegacy' else 0),'READY 64','FOCUS 1']
    for k,b in [('BASE',None),('L',1),('M',2),('R',3),('DRAG',1),('RELEASED',None),('DOUBLE',1),('AWAY',None),('BACK',None),('RECOVER',1),('TAIL',None)]:
        if k=='AWAY': lines+=['FOCUS 0']
        if k=='BACK': lines+=['FOCUS 1']
        lines += [f'PHASE {k} {int(k!="AWAY")} 0']
        if b:
            for i,r in enumerate(pairs[b][0]):
                lines += [f'RAW {r}','RAW_CODE 0']
                if mode=='default': lines += [f'LEGACY {pairs[b][1][i]}']
                if k=='DRAG' and i==0 and mode=='default': lines += ['DRAG 1']
            if k=='DOUBLE':
                lines+=['RAW 1','RAW_CODE 0']
                if mode=='default':lines+=['LEGACY 515']
                lines+=['RAW 2','RAW_CODE 0']
                if mode=='default':lines+=['LEGACY 514']
    lines+=['REMOVE 1','DESTROY 1','EXIT 1']
    xi='';trace=''
    for b in [1,2,3,1,1,1,1]:
        for d,n in [('down','Press'),('up','Release')]:
            xi+=f'EVENT type 15 (RawButton{n})\n device: 2 (4)\n detail: {b}\n'
            trace+=f'trace:cursor:X11DRV_GenericEvent Unhandled event 0x{"f" if d=="down" else "10"}\n'
            trace+=f'trace:cursor:X11DRV_Button{n} hwnd 0x123/123 button {b-1} pos (180,140)\n'
    return '\n'.join(lines),xi,trace
for mode in ('default','nolegacy'):
    a,b,c=fake(mode);assert verify(a,b,c,64,mode,4)==('X11_FUNCTIONAL_PASS','CORE_PATH_EXACT','XI2_RAW_HANDLER_NOT_DISPATCHED')
    bad=[(a.replace('RAW 1\n','RAW 1\nRAW 1\n',1),b,c),
         (a.replace('RAW 2\n','',1),b,c),
         (a.replace('FOCUS 0\n',''),b,c),
         (a.replace('REMOVE 1','REMOVE 0'),b,c),
         (a.replace('PHASE AWAY 0','PHASE AWAY 1'),b,c),
         (a.replace('PHASE RELEASED 1 0','PHASE RELEASED 1 1'),b,c),
         (a,b.replace('device: 2 (4)','device: 2 (9)',1),c),
         (a,b.replace('detail: 1','detail: 2',1),c),
         (a,b,c.replace('button 0 pos','button 2 pos',1)),
         (a,b,c.replace('Unhandled event 0xf','Unhandled event 0x11',1)),
         (a,b,c+'trace:cursor:X11DRV_RawButtonEvent raw button 0 (raw: 1) down\n'),
         (a,b,c+'trace:cursor:X11DRV_ButtonPress hwnd 0x123/123 button 0 pos (180,140)\n')]
    if mode=='nolegacy': bad.append((a.replace('RAW 1\n','LEGACY 513\nRAW 1\n',1),b,c))
    else: bad.append((a.replace('LEGACY 513\n','',1),b,c))
    for triple in bad:
        try: verify(*triple,64,mode,4)
        except AssertionError: pass
        else: raise RuntimeError('false pass')
print('2 positive + 26 negative oracle controls passed')
