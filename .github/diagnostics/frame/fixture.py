"""Supply synthetic data only. Never connect to the session bus."""
import array,fcntl,os,socket,struct,subprocess,sys,time

def run(cmd,case):
    env=os.environ.copy()
    env.pop("CP_FRAME_ONCE",None)
    if case=="off":
        return subprocess.call(cmd,env=env)
    if case=="declined":
        env["CP_FRAME_ONCE"]=str(os.getpid())
        return subprocess.call(cmd,env=env)
    fd=os.memfd_create("checker",os.MFD_ALLOW_SEALING|os.MFD_CLOEXEC)
    with os.fdopen(os.dup(fd),"wb") as out:
        out.write(struct.pack("<4sIII",b"CPF1",1280,720,5120))
        for y in range(8):
            row=b"".join(struct.pack("<I",0xff00 if (x+y)%2 else 0xff0000)*80
                         for x in range(16))
            out.write(row*90)
    fcntl.fcntl(fd,getattr(fcntl,"F_ADD_SEALS",1033),15)
    server=None
    try:
        server=socket.socket(socket.AF_UNIX)
        server.bind('\0cp-client-'+str(os.getpid()))
        server.listen(4)
        env['CP_FRAME_ONCE']=str(os.getpid())
    except OSError:
        os.close(fd)
        if server:server.close()
        return subprocess.call(cmd,env=env)
    try:
        child=subprocess.Popen(cmd,env=env)
        end=time.monotonic()+15
        while time.monotonic()<end and child.poll() is None:
            server.settimeout(.2)
            try:
                conn,_=server.accept()
                with conn:
                    pid,uid,_=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
                    if (pid,uid)!=(child.pid,os.getuid()):
                        continue
                    conn.settimeout(.2)
                    conn.sendmsg([b'F'],[(socket.SOL_SOCKET,socket.SCM_RIGHTS,array.array('i',[fd]))])
                    break
            except OSError:
                continue
    finally:
        server.close()
        os.close(fd)
    return child.wait()
sys.exit(run(sys.argv[2:],sys.argv[1]))
