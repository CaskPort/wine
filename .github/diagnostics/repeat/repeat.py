"""CI only. Fixed synthetic data and two repository fixtures, never a portal."""
import array, contextlib, fcntl, os, select, socket, struct, subprocess, sys, time
from pathlib import Path

ADDR='\0cp-client-'+str(os.getpid())

class Pin:
    def __init__(self,pid):
        self.pid=pid
        self.pfd=os.pidfd_open(pid)
        self.maps=open(f'/proc/{pid}/maps','rb',buffering=0)
        self.image=os.stat(f'/proc/{pid}/exe')
    def live(self):
        try:
            # An opened maps file references the original mm across same-file exec.
            self.maps.seek(0)
            return (not select.select([self.pfd],[],[],0)[0] and bool(self.maps.read(1))
                and os.path.samestat(self.image,os.stat(f'/proc/{self.pid}/exe')))
        except OSError:return False
    def close(self):
        self.maps.close()
        os.close(self.pfd)

@contextlib.contextmanager
def prepared(pin,seq):
    with os.fdopen(os.memfd_create('synthetic',os.MFD_ALLOW_SEALING|os.MFD_CLOEXEC),'wb') as f:
        f.write(struct.pack('<4sIII',b'CPF1',1280,720,5120))
        for y in range(8):
            f.write(b''.join(struct.pack('<I',0xff00 if (x+y+seq)%2 else 0xff0000)*80 for x in range(16))*90)
        f.flush()
        fcntl.fcntl(f,1033,15)
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(ADDR)
            listener.listen(4)
            listener.setblocking(False)
            end=time.monotonic()+2
            def serve():
                if listener.fileno()<0:return False
                try:
                    conn,_=listener.accept()
                except BlockingIOError:return False
                with conn:
                    cred=conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12)
                    if struct.unpack('3i',cred)[:2]!=(pin.pid,os.getuid()):return False
                    listener.close()
                    if not pin.live() or time.monotonic()>=end:return False
                    conn.setblocking(False)
                    return conn.sendmsg([b'F'],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[f.fileno()]))])==1
            yield listener,serve

def run(name):
    assert name in ('screen','desktop')
    env=dict(os.environ,CP_FRAME_ONCE=str(os.getpid()))
    cmd=[env['WINELOADER'],str(Path.cwd()/('repeat-'+name+'.exe'))]
    with subprocess.Popen(cmd,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,bufsize=0) as child:
        try:
            assert child.stdout.readline().strip()==b'READY'
            pin=Pin(child.pid)
            print('pinned',child.pid,os.path.basename(os.readlink(f'/proc/{child.pid}/exe')),flush=True)
            try:
                baseline=None
                for i,action in enumerate(('idle','A','spent','declined','B','spent')):
                    armed=action in ('A','B')
                    with (prepared(pin,int(action=='B')) if armed else contextlib.nullcontext()) as slot:
                        child.stdin.write(b'R')
                        sent=False
                        while True:
                            wait=[child.stdout]
                            if armed and not sent:wait.append(slot[0])
                            ready=select.select(wait,[],[],5)[0]
                            assert ready,'timeout'
                            if child.stdout in ready:break
                            sent=slot[1]()
                        row=child.stdout.readline().decode().strip()
                    print(name,action,row,'sent',sent,flush=True)
                    fields=dict(x.split('=') for x in row.split())
                    assert fields['ok']=='1' and int(fields['read'])==i
                    if i==0:baseline=fields['hash']
                    if env['WINE_GRAPHICS_DRIVER']=='wayland' and armed:
                        assert sent and fields['pattern']=='921600' and fields['white']=='0'
                    else:
                        assert not sent and fields['hash']==baseline and fields['pattern']=='0'
                        if env['WINE_GRAPHICS_DRIVER']=='wayland':assert fields['white']=='921600'
                assert child.wait(timeout=10)==0
            finally:pin.close()
        finally:
            if child.poll() is None:child.kill()

if __name__=='__main__':run(sys.argv[1])
