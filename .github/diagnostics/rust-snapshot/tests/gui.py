# Use only the disposable host-side Xvfb from CI.
import os, subprocess, sys, time
from PIL import ImageGrab
assert os.environ['DISPLAY']==':89'
p=subprocess.Popen(['target/release/caskport-wine-snapshot','desktop',*sys.argv[1:]])
for _ in range(600):
    assert p.poll() is None, 'desktop exited early'
    if ImageGrab.grab(xdisplay=':89').getpixel((500,400))[:3]==(201,37,143):
        print('PE32 pixels visible on synthetic viewer',flush=True)
        subprocess.run(['xdotool','mousemove','500','400','click','--repeat','3','--delay','300','1'],check=True)
        assert p.wait(timeout=25)==0
        print('Private PE32 acknowledged click and exited')
        break
    time.sleep(.15)
else:
    raise RuntimeError('No synthetic frame')
