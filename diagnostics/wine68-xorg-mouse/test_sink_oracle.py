from sink_oracle import verify
def sample(mode):
    a=['REGISTER '+str(256 if mode=='inputsink' else 0),'READY 64','FOCUS 1','PHASE BASE 1 0','PHASE FOREGROUND 1 0','RAW 1','RAW_CODE 0','LEGACY 513','RAW 2','RAW_CODE 0','LEGACY 514','FOCUS 0','PHASE AWAY 0 0']
    if mode=='inputsink':
        for r in (1,2,4,8):a+=['RAW '+str(r),'RAW_CODE 1']
    a+=['FOCUS 1','PHASE BACK 1 0','RAW 1','RAW_CODE 0','LEGACY 513','RAW 2','RAW_CODE 0','LEGACY 514','PHASE TAIL 1 0','REMOVE 1','DESTROY 1','EXIT 1']
    xi=''
    for b in (1,1,3,1):
        for e in ('Press','Release'):xi+=f'EVENT type 15 (RawButton{e})\n device: 2 (4)\n detail: {b}\n'
    native='NATIVE_READY\nNATIVE_FOCUS 1\nNATIVE_BUTTON 1 down 0\nNATIVE_BUTTON 1 up 0\nNATIVE_BUTTON 3 down 0\nNATIVE_BUTTON 3 up 0\n'
    return '\n'.join(a),xi,native
for mode in ('inputsink','bgdefault'):
    a,b,c=sample(mode);verify(a,b,c,64,mode,4)
    bad=[(a.replace('FOCUS 0\n',''),b,c),(a.replace('PHASE AWAY 0 0','PHASE AWAY 1 0'),b,c),
         (a.replace('LEGACY 513\n','',1),b,c),(a,b.replace('device: 2 (4)','device: 2 (8)',1),c),
         (a,b,c.replace('NATIVE_BUTTON 1 down 0','NATIVE_BUTTON 1 down 1')),
         (a,b,c.replace('NATIVE_BUTTON 3 up 0\n',''))]
    if mode=='inputsink':
        bad += [(a.replace('RAW 4\nRAW_CODE 1\n',''),b,c),(a.replace('RAW_CODE 1','RAW_CODE 0',1),b,c),(a.replace('PHASE AWAY 0 0','PHASE AWAY 0 0\nLEGACY 513'),b,c)]
    else:bad += [(a.replace('PHASE AWAY 0 0','PHASE AWAY 0 0\nRAW 1\nRAW_CODE 1'),b,c)]
    for triple in bad:
        try:verify(*triple,64,mode,4)
        except AssertionError:pass
        else:raise RuntimeError('false pass')
print('2 background positive +16 negative controls passed')
