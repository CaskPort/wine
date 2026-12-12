from repeat import *
def main():
    count=len(os.listdir('/proc/self/fd'))
    parent,child=socket.socketpair()
    pid=os.fork()
    if pid==0:
        parent.close()
        while cmd:=child.recv(1):
            with socket.socket(socket.AF_UNIX) as s:
                try:s.connect(ADDR)
                except ConnectionRefusedError:child.send(b'-');continue
                child.send(b'Q')
                try:msg,anc,flags,_=s.recvmsg(1,socket.CMSG_SPACE(4),socket.MSG_CMSG_CLOEXEC)
                except ConnectionResetError:child.send(b"-");continue
                if not msg:child.send(b'-');continue
                fd,=struct.unpack('i',anc[0][2])
                assert fcntl.fcntl(fd,1034)==15
                child.send(os.pread(fd,4,16))
                os.close(fd)
        os._exit(0)
    child.close()
    pin=Pin(pid)
    try:
        for case in ['cancel','timeout','A','B']:
            with prepared(pin,int(case=='B')) as (_,serve):
                parent.send(b'?')
                assert parent.recv(1)==b'Q'
                if case=='cancel':_.close();assert parent.recv(1)==b'-';continue
                if case=='timeout':
                    time.sleep(2.1)
                    assert not serve() and parent.recv(1)==b'-'
                else:
                    assert serve() and not serve()
                    assert parent.recv(4)==struct.pack('<I',0xff0000 if case=='A' else 0xff00)
            parent.send(b'?')
            assert parent.recv(1)==b'-'
    finally:
        parent.close()
        pin.close()
        assert os.waitpid(pid,0)[1]==0
    assert count==len(os.listdir('/proc/self/fd'))
    print('PASS cancel expiry A B replay fd')
main()
