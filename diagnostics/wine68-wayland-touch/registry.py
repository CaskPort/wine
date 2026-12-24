"""Native Wayland socket global/seat-capability preflight; no input injection."""
import socket,struct,sys
def words(*items):return struct.pack('='+str(len(items))+'I',*items)
def request(s,obj,opcode,payload=b''):
    s.sendall(words(obj,((8+len(payload))<<16)|opcode)+payload)
def read(s,n):
    b=b''
    while len(b)<n:
        q=s.recv(n-len(b))
        if not q:raise RuntimeError('wayland socket closed')
        b+=q
    return b
def message(s):
    obj,h=struct.unpack('=II',read(s,8));size=h>>16
    assert 8<=size<=65532 and not size%4
    data=read(s,size-8)
    if obj==1 and (h&65535)==0:raise RuntimeError('Wayland protocol error')
    return obj,h&65535,data
def registry(path):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as s:
        s.settimeout(4);s.connect(path)
        request(s,1,1,words(2));request(s,1,0,words(3))
        globals=[]
        while True:
            obj,op,data=message(s)
            if obj==3 and op==0:break
            if obj==2 and op==0:
                name,n=struct.unpack_from('=II',data)
                assert n>0 and data[8+n-1]==0
                iface=data[8:8+n-1].decode('ascii')
                version,=struct.unpack_from('=I',data,8+((n+3)&~3))
                globals.append((name,iface,version))
        xdg=[v for _,i,v in globals if i=='xdg_wm_base']
        seats=[(n,v) for n,i,v in globals if i=='wl_seat']
        outputs=[n for n,i,v in globals if i=='wl_output']
        assert len(xdg)==len(seats)==len(outputs)==1 and xdg[0]>=3 and seats[0][1]>=1,(xdg,seats,outputs)
        name,_=seats[0];iface=b'wl_seat\0'
        request(s,2,0,words(name,len(iface))+iface.ljust((len(iface)+3)&~3,b'\0')+words(1,4))
        request(s,1,0,words(5));caps=[]
        while True:
            obj,op,data=message(s)
            if obj==5 and op==0:break
            if obj==4 and op==0:
                c,=struct.unpack('=I',data);caps.append(c)
        assert len(caps)==1 and (caps[0]&4) and (caps[0]&3)==3,caps
        print('WAYLAND_REGISTRY_PASS xdg_wm_base',xdg[0],'seat_capabilities',caps[0],'one_output')
if __name__=='__main__':registry(sys.argv[1])
