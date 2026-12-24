"""Root-owned offline guest fixture orchestration; no owner PC/physical devices."""
import os
from pathlib import Path
import re
import select
import subprocess
import time

WORK=Path('/test')
IDENTITY='HID_ID=0003:0000F123:0000C401'
EXPECTED={
    'a': [('02a451','0135a1'),('02a452','0135a2'),('02a453','0135a3')],
    'b0':[('02b461','0145b1')],
    'b1':[('02b471','0145c1')],
}

def paths(serial):
    found=[]
    for node in Path('/dev').glob('hidraw*'):
        if not re.fullmatch(r'hidraw\d+',node.name):
            continue
        try:
            lines=(Path('/sys/class/hidraw')/node.name/'device/uevent').read_text().splitlines()
        except FileNotFoundError:
            continue
        if IDENTITY in lines and f'HID_UNIQ={serial}' in lines:
            found.append(node)
    return found

def snapshot(a,b,expect_b):
    ap,bp=paths(a),paths(b)
    if (len(ap)!=1 or len(bp)!=expect_b or (bp and ap[0]==bp[0]) or
        set(Path('/dev').glob('hidraw*')) != set(ap+bp)):
        raise RuntimeError(f'actual HID twin counts A={len(ap)} B={len(bp)}')
    return ap[0],bp[0] if bp else None

class Fixture:
    def __init__(self, role, serial, log):
        self.role,self.serial,self.log=role,serial,log
        self.proc=None
        try:
            with log.open('w') as f:
                self.proc=subprocess.Popen([str(WORK/'fixture'),role,serial],stdin=subprocess.PIPE,
                                            stdout=f,stderr=subprocess.STDOUT)
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                text=log.read_text()
                ready=re.search(r'^READY '+re.escape(serial)+r' (/dev/hidraw\d+)$',text,re.M)
                if ready:
                    self.node=Path(ready.group(1))
                    if paths(serial)!=[self.node]:
                        raise RuntimeError('fixture node does not match exact serial')
                    return
                if self.proc.poll() is not None:
                    break
                time.sleep(.05)
            raise RuntimeError(f'fixture not ready: {role}')
        except BaseException:
            self.abort()
            raise

    def stop(self):
        self.proc.stdin.close()
        if self.proc.wait(timeout=12)!=0:
            raise RuntimeError(f'fixture teardown failed: {self.role}')
        log=self.log.read_text().splitlines()
        assert log.count(f'HIDRAW_DESCRIPTOR_PASS bytes=38 serial={self.serial}')==1
        for kind,column in [('FIXTURE_OUTPUT_MATCH',0),('FIXTURE_INPUT_SENT',1)]:
            found=[line.split()[-1] for line in log if line.startswith(kind+' ')]
            assert found==[pair[column] for pair in EXPECTED[self.role]], (kind,found)
        assert 'UHID_DESTROY_PASS' in log and 'FIXTURE_SERIAL_GONE' in log
        assert not paths(self.serial)
        self.proc=None

    def abort(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait(timeout=5)
            if self.proc.stdin and not self.proc.stdin.closed:
                self.proc.stdin.close()
            self.proc=None

def exchange(fd, role, step):
    out,expected=map(bytes.fromhex,EXPECTED[role][step])
    if os.write(fd,out)!=len(out):
        raise RuntimeError('native output length')
    poller=select.poll()
    poller.register(fd,select.POLLIN)
    events=poller.poll(5000)
    if not events or not (events[0][1]&select.POLLIN):
        raise RuntimeError('native input timeout')
    actual=os.read(fd,64)
    assert actual==expected,(role,step,actual.hex())
    print(f'NATIVE_EXCHANGE_PASS {role} {step} {actual.hex()}',flush=True)
