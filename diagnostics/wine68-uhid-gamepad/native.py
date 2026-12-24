"""Actual guest UHID gamepad descriptor, native hidraw and evdev transitions."""
import fcntl
import os
import select
import struct
import time
from pathlib import Path
from peers import Fixture,REPORTS,STATES

if os.getuid()!=0 or os.environ.get('CASK_UHID_GUEST')!='1' or set(os.listdir('/sys/class/net'))!={'lo'}:
    raise SystemExit('Guest-only native control')
assert not list(Path('/dev').glob('hidraw*'))
f=Fixture('CaskGamepad-native',Path('/results/native-fixture.log'))
raw=ev=None
try:
    raw=os.open(f.raw,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    ev=os.open(f.evdev,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW)
    # Linux input UAPI EVIOCGABS and EVIOCGKEY on the x86_64 guest.
    def abs_info(code):
        data=bytearray(24)
        fcntl.ioctl(ev,0x80184540+code,data,True)
        return struct.unpack('=iiiiii',data)
    xinfo,yinfo=abs_info(0),abs_info(1)
    assert xinfo[1:3]==(-127,127) and yinfo[1:3]==(-127,127)
    keys=bytearray(64)
    fcntl.ioctl(ev,0x80404518,keys,True)
    button_codes=[0x130,0x131,0x132,0x133]
    def key_down(code):return bool(keys[code//8]&(1<<(code%8)))
    x,y=xinfo[0],yinfo[0]
    mask=sum(1<<i for i,c in enumerate(button_codes) if key_down(c))
    assert (x,y,mask)==(0,0,0),(x,y,mask)
    pollraw=select.poll();pollraw.register(raw,select.POLLIN)
    pollev=select.poll();pollev.register(ev,select.POLLIN)
    event=struct.Struct('@llHHi')
    assert event.size==24
    for step,expected in enumerate(STATES):
        previous=(x,y,mask)
        f.send(step)
        events=pollraw.poll(5000)
        assert events and events[0][1]&select.POLLIN
        actual=os.read(raw,64)
        assert actual==REPORTS[step],actual.hex()
        print(f'NATIVE_HIDRAW_STATE_PASS {step} {actual.hex()}',flush=True)
        deadline=time.monotonic()+5
        changed=set();completed=False
        while time.monotonic()<deadline and not completed:
            if not pollev.poll(max(1,int((deadline-time.monotonic())*1000))):break
            data=os.read(ev,event.size*64)
            assert data and len(data)%event.size==0
            for _,_,typ,code,value in event.iter_unpack(data):
                if typ==3 and code in (0,1):
                    if code==0:x=value
                    else:y=value
                    changed.add(('axis',code))
                elif typ==1 and code in button_codes:
                    i=button_codes.index(code)
                    assert value in (0,1)
                    if value:mask|=1<<i
                    else:mask&=~(1<<i)
                    changed.add(('button',i))
                elif typ==0:
                    assert code==0,('SYN_DROPPED/unsupported',code)
                    if (x,y,mask)==expected:
                        assert changed=={('axis',i) for i in range(2) if previous[i]!=expected[i]}|{('button',i) for i in range(4) if (previous[2]^expected[2])&(1<<i)}
                        completed=True
                elif typ!=4:
                    raise AssertionError((typ,code,value))
        assert completed,(step,(x,y,mask),expected,changed)
        print(f'NATIVE_EVDEV_STATE_PASS {step} {x} {y} {mask}',flush=True)
    os.close(raw);raw=None
    os.close(ev);ev=None
    f.stop()
    assert not list(Path('/dev').glob('hidraw*'))
    print('NATIVE_GAMEPAD_HIDRAW_EVDEV_PASS',flush=True)
finally:
    if raw is not None:os.close(raw)
    if ev is not None:os.close(ev)
    f.abort()
