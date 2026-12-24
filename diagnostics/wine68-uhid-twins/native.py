"""Actual guest kernel UHID/hidraw twin controls, no Wine yet."""
import errno
import os
from pathlib import Path
from peers import Fixture,exchange,snapshot

if os.getuid()!=0 or os.environ.get('CASK_UHID_GUEST')!='1' or set(os.listdir('/sys/class/net'))!={'lo'}:
    raise SystemExit('Guest-only native control')
a_serial='CaskUHID-native-A'; b_serial='CaskUHID-native-B'
results=Path('/results')
fixtures=[]
raw=[]
try:
    assert not list(Path('/dev').glob('hidraw*'))
    a=Fixture('a',a_serial,results/'native-a.log'); fixtures.append(a)
    b=Fixture('b0',b_serial,results/'native-b0.log'); fixtures.append(b)
    anode,bnode=snapshot(a_serial,b_serial,1)
    af=os.open(anode,os.O_RDWR|os.O_NONBLOCK|os.O_NOFOLLOW);raw.append(af)
    bf=os.open(bnode,os.O_RDWR|os.O_NONBLOCK|os.O_NOFOLLOW);raw.append(bf)
    exchange(af,'a',0);exchange(bf,'b0',0)
    b.stop()
    assert snapshot(a_serial,b_serial,0)[0]==anode
    try:
        os.write(bf,bytes.fromhex('02b461'))
    except OSError as e:
        assert e.errno in (errno.ENODEV,errno.EIO,errno.ENXIO,errno.ESHUTDOWN)
        print(f'NATIVE_STALE_B_REJECTED errno={e.errno}',flush=True)
    else:
        raise AssertionError('removed B fd still accepts output')
    exchange(af,'a',1)
    os.close(bf);raw.remove(bf)
    b1=Fixture('b1',b_serial,results/'native-b1.log');fixtures.append(b1)
    anew,bnew=snapshot(a_serial,b_serial,1)
    assert anew==anode
    bf=os.open(bnew,os.O_RDWR|os.O_NONBLOCK|os.O_NOFOLLOW);raw.append(bf)
    exchange(af,'a',2);exchange(bf,'b1',0)
    os.close(af);raw.remove(af)
    os.close(bf);raw.remove(bf)
    b1.stop();a.stop()
    assert not list(Path('/dev').glob('hidraw*'))
    print('NATIVE_TWIN_HID_LIFECYCLE_PASS',flush=True)
finally:
    for fd in raw:
        os.close(fd)
    for f in fixtures:
        f.abort()
