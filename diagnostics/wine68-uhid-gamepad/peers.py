"""Root-owned offline guest synthetic gamepad fixture supervisor."""
import os
from pathlib import Path
import re
import subprocess
import time
WORK=Path('/test')
REPORTS=(bytes.fromhex('017f8109'),bytes.fromhex('01817f02'),bytes.fromhex('01000000'))
STATES=((127,-127,9),(-127,127,2),(0,0,0))
class Fixture:
    def __init__(self,serial,log):
        self.serial,self.log=serial,log
        self.proc=None
        self.step=0
        try:
            with log.open('w') as f:
                self.proc=subprocess.Popen([str(WORK/'fixture'),serial],stdin=subprocess.PIPE,
                                            stdout=f,stderr=subprocess.STDOUT)
            deadline=time.monotonic()+10
            while time.monotonic()<deadline:
                ready=re.search(r'^READY '+re.escape(serial)+r' (/dev/hidraw\d+) (/dev/input/event\d+)$',log.read_text(),re.M)
                if ready:
                    self.raw,self.evdev=map(Path,ready.groups())
                    assert self.evdev.is_char_device() and self.raw.is_char_device()
                    return
                if self.proc.poll() is not None:break
                time.sleep(.05)
            raise RuntimeError('gamepad fixture not ready')
        except BaseException:
            self.abort();raise
    def send(self,step):
        assert step==self.step and self.proc.poll() is None
        self.proc.stdin.write(f'STEP {step}\n'.encode());self.proc.stdin.flush()
        self.step+=1
    def stop(self):
        assert self.step==3
        self.proc.stdin.close()
        if self.proc.wait(timeout=12)!=0:raise RuntimeError('fixture teardown failed')
        lines=self.log.read_text().splitlines()
        assert f'HIDRAW_DESCRIPTOR_PASS bytes=45 serial={self.serial}' in lines
        assert f'EVDEV_CAPS_PASS serial={self.serial} axes=-127:127 buttons=4' in lines
        assert [l for l in lines if l.startswith('FIXTURE_STATE_SENT ')]==[
            f'FIXTURE_STATE_SENT {i} {report.hex()}' for i,report in enumerate(REPORTS)]
        assert 'UHID_DESTROY_PASS' in lines and 'FIXTURE_SERIAL_GONE' in lines
        assert not self.raw.exists() and not self.evdev.exists()
        self.proc=None
    def abort(self):
        if self.proc is not None:
            if self.proc.poll() is None:self.proc.kill()
            self.proc.wait(timeout=5)
            if self.proc.stdin and not self.proc.stdin.closed:self.proc.stdin.close()
            self.proc=None
