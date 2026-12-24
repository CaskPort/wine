from sink_oracle import verify
def sample(mode):
    a=['REGISTER '+str(256 if mode=='inputsink' else 0),'READY 64','FOCUS 1','PHASE BASE 1 0','PHASE FOREGROUND 1 0','RAW 1','RAW_CODE 0','LEGACY 513','RAW 2','RAW_CODE 0','LEGACY 514','FOCUS 0','PHASE AWAY 0 0']
    if mode=='inputsink':
        for r in (1,2,4,8):a+=['RAW '+str(r),'RAW_CODE 1']
    a+=['PHASE AWAY_END 0 0','FOCUS 1','PHASE BACK 1 0','RAW 1','RAW_CODE 0','LEGACY 513','RAW 2','RAW_CODE 0','LEGACY 514','PHASE TAIL 1 0','REMOVE 1','DESTROY 1','EXIT 1']
    xi=''
    for b in (1,1,3,1):
        for e in ('Press','Release'):xi+=f'EVENT type 15 (RawButton{e})\n device: 2 (4)\n detail: {b}\n'
    native='NATIVE_READY\nNATIVE_FOCUS 1\nNATIVE_BUTTON 1 down 0 1\nNATIVE_BUTTON 1 up 0 1\nNATIVE_BUTTON 3 down 0 1\nNATIVE_BUTTON 3 up 0 1\n'
    pointer=''.join(f'{k} NATIVE_QUERY_OK 123 770 250 150 150 focus 123 active 123 root-child 999\n' for k in ['AWAY_READY','1-before-down','1-after-down','1-before-up','1-after-up','3-before-down','3-after-down','3-before-up','3-after-up','AWAY_END'])
    expanded=[];seq=0
    for l in a:
        if l.startswith('PHASE '):
            _,name,f,_=l.split()
            for _ in range(2):
                seq+=1;expanded.append(f'STATE {seq} {f} {f} 0')
            expanded.extend([l,f'FOREGROUND {name} {f}'])
        else:expanded.append(l)
    return '\n'.join(expanded),xi,native,pointer
for mode in ('inputsink','bgdefault'):
    a,b,c,d=sample(mode);verify(a,b,c,d,64,mode,4)
    bad=[(a.replace('FOCUS 0\n',''),b,c,d),(a.replace('PHASE AWAY 0 0','PHASE AWAY 1 0'),b,c,d),
         (a.replace('LEGACY 513\n','',1),b,c,d),(a,b.replace('device: 2 (4)','device: 2 (8)',1),c,d),
         (a,b,c.replace('NATIVE_BUTTON 1 down 0 1','NATIVE_BUTTON 1 down 1 1'),d),
         (a,b,c.replace('NATIVE_BUTTON 3 up 0 1\n',''),d)]
    bad += [(a.replace('FOREGROUND AWAY 0','FOREGROUND AWAY 1'),b,c,d),
            (a.replace('STATE 1 1 1 0','STATE 1 1 0 0'),b,c,d),
            (a,b,c,d.replace('1-after-down NATIVE_QUERY_OK','1-after-down INVALID')),
            (a,b,c,d.replace('123 770 250','124 770 250',1)),
            (a,b,c,d.replace('active 123','active 124')),
            (a.replace('PHASE AWAY_END 0 0','FOCUS 1\nPHASE AWAY_END 0 0'),b,c,d),
            (a,b,c.replace('NATIVE_BUTTON 1 down 0 1','NATIVE_BUTTON 1 down 0 0'),d)]
    if mode=='inputsink':
        bad += [(a.replace('RAW 4\nRAW_CODE 1\n',''),b,c,d),(a.replace('RAW_CODE 1','RAW_CODE 0',1),b,c,d),(a.replace('PHASE AWAY 0 0','PHASE AWAY 0 0\nLEGACY 513'),b,c,d)]
    else:bad += [(a.replace('PHASE AWAY 0 0','PHASE AWAY 0 0\nRAW 1\nRAW_CODE 1'),b,c,d)]
    for triple in bad:
        try:verify(*triple,64,mode,4)
        except AssertionError:pass
        else:raise RuntimeError('false pass')
print('2 background positive +30 negative controls passed')
