from repeat import *
def check():
    start=len(os.listdir('/proc/self/fd'))
    with subprocess.Popen([sys.executable,'-I','-c','import os,sys;print("ready",flush=True);input();os.execv(sys.executable,[sys.executable,"-I","-c","print(123,flush=True);input()"])'],stdin=-1,stdout=-1) as c:
        assert c.stdout.readline().strip()==b'ready'
        pin=Pin(c.pid)
        try:
            assert pin.live()
            with prepared(pin,0) as (_,serve):
                with socket.socket(socket.AF_UNIX) as s:
                    s.connect(ADDR)
                    assert not serve() and s.recv(1)==b''
            c.stdin.write(b'\n');c.stdin.flush()
            assert c.stdout.readline().strip()==b'123'
            assert not pin.live()
            c.stdin.write(b'\n');c.stdin.flush()
            assert c.wait()==0 and not pin.live()
        finally:pin.close()
    assert len(os.listdir('/proc/self/fd'))==start
    print('PASS unrelated peer, same-binary exec, exit, FD balance')
if __name__=='__main__':check()
