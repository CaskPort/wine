from test_sink_oracle import sample
from sink_oracle import verify
def fixture(mode):
    a,b,c,d=sample(mode)
    # Insert a distinct real-activation phase into the synthetic record.
    ix=a.rindex('FOCUS 1')
    raws='RAW 1\nRAW_CODE 1\nRAW 2\nRAW_CODE 0\n' if mode=='inputsink' else 'RAW 2\nRAW_CODE 0\n'
    a=a[:ix]+('STATE 100 0 0 0\nSTATE 101 0 0 0\nPHASE ACTIVATE 0 0\nFOREGROUND ACTIVATE 0\n'
        +raws+'LEGACY 513\nLEGACY 514\nFOCUS 1\nSTATE 102 1 1 0\nSTATE 103 1 1 0\n'
        +'PHASE ACTIVATE_END 1 0\nFOREGROUND ACTIVATE_END 1\n')+a[ix+len('FOCUS 1\n'):]
    for ev in ('Press','Release'):
        b+=f'EVENT type 15 (RawButton{ev})\n device: 2 (4)\n detail: 1\n'
    hit=('before-down NATIVE_HIT 456 230 220 180 140 focus 123 active 123 root-child 777\n'
         'after-down NATIVE_HIT 456 230 220 180 140 focus 456 active 0 root-child 777\n'
         'after-up NATIVE_HIT 456 230 220 180 140 focus 456 active 0 root-child 777\n'
         'after-focus WINE_X11_WINDOW 456 override 0 viewable 1 parent 777 input_hint 0 take_focus 1 active 0 focus 456 within 1\n')
    return a,b,c,d,hit
count=0
for mode in ('inputsink','bgdefault'):
    a,b,c,d,e=fixture(mode)
    verify(a,b,c,d,64,mode,4,e)
    bad=[(a.replace('FOREGROUND ACTIVATE 0','FOREGROUND ACTIVATE 1'),b,c,d,e),
         (a,b,c,d,e.replace('focus 123 active 123','focus 456 active 123')),
         (a,b,c,d,e.replace('after-up NATIVE_HIT 456','after-up NATIVE_HIT 999')),
         (a,b,c,d,e.replace('within 1','within 0')),
         (a.replace('PHASE ACTIVATE_END 1 0','PHASE ACTIVATE_END 0 0'),b,c,d,e),
         (a.replace('PHASE ACTIVATE_END 1 0','PHASE ACTIVATE_END 1 0\nRAW 1\nRAW_CODE 0'),b,c,d,e),
         (a.replace('PHASE ACTIVATE 0 0','PHASE ACTIVATE 0 0\nRAW 1\nRAW_CODE 1\nRAW 1\nRAW_CODE 1'),b,c,d,e)]
    for aa,bb,cc,dd,ee in bad:
        try:verify(aa,bb,cc,dd,64,mode,4,ee)
        except AssertionError:count+=1
        else:raise RuntimeError('false pass')
print(f'ACTIVATION_CONTROL_PASS 2+{count} synthetic')

# Known historical failure is allowed only for the explicitly labeled reference.
a,b,c,d,e=fixture('inputsink')
start=a.index('PHASE AWAY 0 0');end=a.index('PHASE AWAY_END 0 0')
# Remove raw-only pairs from the stable away phase, not activation/foreground.
import re
away=re.sub(r'(?m)^RAW(?:_CODE)? [0-9]+\n','',a[start:end]);a=a[:start]+away+a[end:]
verify(a,b,c,d,64,'inputsink',4,e,activation_reference=True)
try:verify(a,b,c,d,64,'inputsink',4,e)
except AssertionError:print('REFERENCE_ONLY_KNOWN_AWAY_RED_PASS')
else:raise AssertionError('production gate accepted known away failure')
