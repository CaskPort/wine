# Runs entirely inside the container. Never expose X11 to the viewer.
import os, subprocess, sys, select, time
from PIL import Image
from Xlib import X, display
from Xlib.ext import xtest

with open('/tmp/client.exe', 'xb') as out:
    left = int(sys.argv[1])
    while left:
        chunk = os.read(0, min(left, 65536))
        if not chunk:
            sys.exit(1)
        out.write(chunk)
        left -= len(chunk)
null = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL)
subprocess.run(['/runtime/bin/wine','wineboot','-u'], check=True, **null)
d = display.Display(':77')
client = subprocess.Popen(['/runtime/bin/wine','/tmp/client.exe',*sys.argv[2:]], **null)
buf = b''
while client.poll() is None:
    while select.select([0], [], [], 0)[0]:
        data = os.read(0,4096)
        if not data:
            sys.exit(0)
        buf += data
        while b'\n' in buf:
            line, buf = buf.split(b'\n',1)
            kind, x, y, detail = map(int,line.split())
            if kind in (X.KeyPress,X.KeyRelease):
                key = d.keysym_to_keycode(detail)
                if key:
                    xtest.fake_input(d,kind,key)
            else:
                xtest.fake_input(d,X.MotionNotify,x=x,y=y)
                if kind in (X.ButtonPress,X.ButtonRelease):
                    xtest.fake_input(d,kind,detail)
    d.sync()
    raw = d.screen().root.get_image(0,0,1280,720,X.ZPixmap,0xffffffff)
    pixels = Image.frombytes("RGB",(1280,720),raw.data,"raw","BGRX").tobytes()
    assert len(pixels)==1280*720*3
    sys.stdout.buffer.write(pixels)
    sys.stdout.buffer.flush()
    time.sleep(.06)
sys.exit(client.returncode)
