#!/usr/bin/env python3
"""Native Xorg serial-fence discriminator; no Wine process or user X server.
Launches only new Xorg dummy display with private Xauthority and synthetic XTEST.
Requires Dot Cloud/hosted isolated environment supplied by caller.
"""
import ctypes as C,ctypes.util,hashlib,os,subprocess as sp,tempfile,pathlib,re,sys,time,json,signal
from pathlib import Path
def req(ok,label):
    if not ok:raise AssertionError(label)
P=C.c_void_p;I=C.c_int;U=C.c_uint;L=C.c_ulong;B=C.c_ubyte;D=C.c_double
class Mask(C.Structure):
    _fields_=[('deviceid',I),('mask_len',I),('mask',C.POINTER(B))]
class Valuators(C.Structure):
    _fields_=[('mask_len',I),('mask',C.POINTER(B)),('values',C.POINTER(D))]
class Device(C.Structure):
    _fields_=[('deviceid',I),('name',C.c_char_p),('use',I),('attachment',I),('enabled',I),('num_classes',I),('classes',P)]
class Raw(C.Structure):
    _fields_=[('type',I),('serial',L),('send_event',I),('display',P),('extension',I),('evtype',I),
              ('time',L),('deviceid',I),('sourceid',I),('detail',I),('flags',I),('valuators',Valuators),
              ('raw_values',C.POINTER(D))]
class Cookie(C.Structure):
    _fields_=[('type',I),('serial',L),('send_event',I),('display',P),('extension',I),('evtype',I),('cookie',U),('data',P)]
class Event(C.Union):
    _fields_=[('type',I),('cookie',Cookie),('pad',C.c_long*24)]
class XError(C.Structure):
    _fields_=[('type',I),('display',P),('resourceid',L),('serial',L),('error_code',B),('request_code',B),('minor_code',B)]
X=C.CDLL('libX11.so.6');Xi=C.CDLL('libXi.so.6');Xt=C.CDLL('libXtst.so.6')
def fn(lib,n,args,res):
    f=getattr(lib,n);f.argtypes=args;f.restype=res;return f
open_display=fn(X,'XOpenDisplay',[C.c_char_p],P)
close_display=fn(X,'XCloseDisplay',[P],I)
root=fn(X,'XDefaultRootWindow',[P],L)
sync=fn(X,'XSync',[P,I],I)
next_request=fn(X,'XNextRequest',[P],L)
processed=fn(X,'XLastKnownRequestProcessed',[P],L)
query_extension=fn(X,'XQueryExtension',[P,C.c_char_p,C.POINTER(I),C.POINTER(I),C.POINTER(I)],I)
xi_version=fn(Xi,'XIQueryVersion',[P,C.POINTER(I),C.POINTER(I)],I)
client_pointer=fn(Xi,'XIGetClientPointer',[P,L,C.POINTER(I)],I)
query_devices=fn(Xi,'XIQueryDevice',[P,I,C.POINTER(I)],C.POINTER(Device))
free_devices=fn(Xi,'XIFreeDeviceInfo',[C.POINTER(Device)],None)
select=fn(Xi,'XISelectEvents',[P,L,C.POINTER(Mask),I],I)
selected=fn(Xi,'XIGetSelectedEvents',[P,L,C.POINTER(I)],C.POINTER(Mask))
free=fn(X,'XFree',[P],I)
pending=fn(X,'XPending',[P],I)
next_event=fn(X,'XNextEvent',[P,C.POINTER(Event)],I)
get_event_data=fn(X,'XGetEventData',[P,C.POINTER(Cookie)],I)
free_event_data=fn(X,'XFreeEventData',[P,C.POINTER(Cookie)],None)
move=fn(Xt,'XTestFakeRelativeMotionEvent',[P,I,I,L],I)
warp=fn(X,'XWarpPointer',[P,L,L,I,I,U,U,I,I],I)
create_window=fn(X,'XCreateSimpleWindow',[P,L,I,I,U,U,U,L,L],L)
intern=fn(X,'XInternAtom',[P,C.c_char_p,I],L)
change=fn(X,'XChangeProperty',[P,L,L,L,I,I,C.POINTER(B),I],I)
get_property=fn(X,'XGetWindowProperty',[P,L,L,C.c_long,C.c_long,I,L,C.POINTER(L),C.POINTER(I),
            C.POINTER(L),C.POINTER(L),C.POINTER(C.POINTER(B))],I)
ErrorHandler=C.CFUNCTYPE(I,P,C.POINTER(XError))
set_error=fn(X,'XSetErrorHandler',[ErrorHandler],P)
errors=[]
@ErrorHandler
def on_error(display,error):
    e=error.contents
    errors.append((e.serial,e.error_code,e.request_code,e.minor_code))
    return 0
set_error(on_error)
def query(d):
    v=I(2);m=I(2);opcode=I();base=I();err=I();pointer=I()
    req(query_extension(d,b'XInputExtension',C.byref(opcode),C.byref(base),C.byref(err)),'XI extension')
    req(xi_version(d,C.byref(v),C.byref(m))==0 and v.value==2 and m.value>=1,('XI2 >=2.1',v.value,m.value))
    req(client_pointer(d,0,C.byref(pointer)) and pointer.value>0,'master pointer')
    return opcode.value,pointer.value
def xtest_source(d,master):
    count=I();rows=query_devices(d,0,C.byref(count));req(bool(rows),'XIQueryDevice')
    try:
        ids=[rows[i].deviceid for i in range(count.value) if rows[i].name==b'Virtual core XTEST pointer' and rows[i].enabled and rows[i].attachment==master]
        req(len(ids)==1 and ids[0]!=master,('actual XTEST source device',ids,master));return ids[0]
    finally:free_devices(rows)
def mask_witness(d,w):
    count=I();rows=selected(d,w,C.byref(count));seen=False
    try:
        for j in range(count.value):
            r=rows[j]
            if r.deviceid==1 and r.mask_len>2 and r.mask[2]&2:seen=True
    finally:
        if rows:free(rows)
    return seen
def checked_select(d,w,on,success=True):
    sync(d,0);errors.clear()
    arr=(B*3)(0,0,2 if on else 0);m=Mask(1,len(arr),arr)
    ret=select(d,w,C.byref(m),1);sync(d,0)
    observed=list(errors);errors.clear()
    if success:
        req(ret==0 and not observed,('checked XISelectEvents',ret,observed))
        req(mask_witness(d,w)==on,('actual selected root mask',on))
    else:req(any(e[1]==3 for e in observed),('expected asynchronous BadWindow error absent',ret,observed))
    return ret,observed
def drain(d,opcode,master,source):
    rows=[]
    while pending(d):
        e=Event();next_event(d,C.byref(e))
        if e.type!=35 or e.cookie.extension!=opcode or e.cookie.evtype!=17:continue
        req(get_event_data(d,C.byref(e.cookie)),'XI2 cookie payload')
        try:
            r=C.cast(e.cookie.data,C.POINTER(Raw)).contents
            req(r.evtype==17 and r.deviceid==master and r.sourceid==source and not r.send_event,'actual master raw motion')
            req((r.serial&0xffffffff)==(e.cookie.serial&0xffffffff),'cookie serial identity')
            vals={};i=0
            for v in range(r.valuators.mask_len*8):
                if r.valuators.mask[v//8]&(1<<(v%8)):
                    vals[v]=r.raw_values[i];i+=1
            req(set(vals)=={0,1},('raw relative axes',vals))
            rows.append((e.cookie.serial&0xffffffff,r.time&0xffffffff,vals[0],vals[1],r.sourceid))
        finally:free_event_data(d,C.byref(e.cookie))
    return rows
def send(d,delta):
    req(move(d,*delta,0),'XTEST relative event')
    sync(d,0)
def fence(d):
    seq=next_request(d)&0xffffffff;sync(d,0)
    got=processed(d)&0xffffffff
    req(((got-seq)&0xffffffff)<=0x100000,('roundtrip sequence',seq,got))
    return seq
def after(seq,row):
    return ((row[0]-seq)&0xffffffff)<0x80000000
def proof(owner,peer,w):
    atom=intern(owner,b'_CASKPORT_RAW_OWNER_PROBE',0);typ=intern(owner,b'CARDINAL',0)
    token=os.urandom(16);buf=(B*16).from_buffer_copy(token)
    change(owner,w,atom,typ,8,0,buf,len(token));sync(owner,0)
    req(not errors,('proof window property error',errors))
    a=L();fmt=I();n=L();remain=L();data=C.POINTER(B)()
    try:
        rc=get_property(peer,w,atom,0,4,0,typ,C.byref(a),C.byref(fmt),C.byref(n),C.byref(remain),C.byref(data))
        req(rc==0 and a.value==typ and fmt.value==8 and n.value==16 and not remain.value and data,'connection proof reply')
        observed=C.string_at(data,n.value)
        req(observed==token and observed!=bytes([token[0]^1])+token[1:],'same X server token proof')
    finally:
        if data:free(data)
    print('NATIVE_CONNECTION_PROOF_PASS (nonce intentionally not printed)',flush=True)
def exercise(display):
    ds=[open_display(display.encode()) for _ in range(3)]
    req(all(ds),'private Xorg display connection')
    try:
        owner,peer,inject=ds
        qo,master=query(owner);qp,mp=query(peer)
        req(master==mp and root(owner)==root(peer),'same X server root/master')
        source=xtest_source(owner,master);req(xtest_source(peer,mp)==source,'same XTEST source')
        w=create_window(owner,root(owner),0,0,1,1,0,0,0)
        req(w,'private proof window')
        proof(owner,peer,w)
        warp(inject,0,root(inject),0,0,0,0,400,300);sync(inject,0)
        checked_select(owner,root(owner),True)
        checked_select(peer,root(peer),True)
        req(not drain(owner,qo,master,source) and not drain(peer,qp,master,source),'initial raw queue not empty')
        old=(23,-11);new=(-19,13)
        # Old sample is received by both, but neither application consumes it yet.
        send(inject,old)
        checked_select(peer,root(peer),False)
        cut=fence(owner)
        send(inject,new);sync(owner,0);sync(peer,0)
        ro=drain(owner,qo,master,source);rp=drain(peer,qp,master,source)
        print('NATIVE_DELAYED_DESELECT_FENCE',json.dumps({'fence':cut,'owner':ro,'peer':rp}),flush=True)
        req([r[2:4] for r in ro]==[old,new] and [r[2:4] for r in rp]==[old],('physical source exact',ro,rp))
        req(not after(cut,ro[0]) and after(cut,ro[1]) and ro[0][1:]==rp[0][1:],
            ('old owner copy must precede fence, new must follow',cut,ro,rp))
        req(sum(1 for r in ro if after(cut,r))+len(rp)==2,'exact one union delivery')
        # Activation race: owner may have pending external sample before reservation;
        # reservation revokes old epoch before native peer selection. After select
        # the peer gets the new sample and owner must remain silent. External gap
        # is explicit; existing peer input is not suppressed.
        external=(7,-21);following=(11,3)
        send(inject,external)
        checked_select(peer,root(peer),True)
        send(inject,following);sync(owner,0);sync(peer,0)
        ro=drain(owner,qo,master,source);rp=drain(peer,qp,master,source)
        print('NATIVE_RESERVATION_ACTIVATION',json.dumps({'owner':ro,'peer':rp}),flush=True)
        req([r[2:4] for r in ro]==[external,following] and [r[2:4] for r in rp]==[following],(ro,rp))
        req(ro[1][1:]==rp[0][1:],'same physical event two connections')
        ret,err=checked_select(peer,0xffffffff,False,success=False)
        req(mask_witness(peer,root(peer)),'failed deselect cannot release reservation')
        print('NATIVE_ASYNC_SELECTION_ERROR_PASS',ret,err,flush=True)
        checked_select(peer,root(peer),False)
        checked_select(owner,root(owner),False)
        print('NATIVE_SERIAL_FENCE_CONTRACT_PASS',flush=True)
    finally:
        for d in reversed(ds):
            if d:close_display(d)

def main():
    req(len(sys.argv)==2,'usage: probe.py /path/to/known/xorg-dummy.conf')
    # No existing X/Wayland display or auth is used. This script starts its own
    # exact display and will only communicate with the generated display.
    config=Path(sys.argv[1]).resolve(strict=True)
    req(config.is_file() and hashlib.sha256(config.read_bytes()).hexdigest()=='06f38d72c5c5cd829299fa2af6bb9a34f0b52c9b619bb3eee72bd82259dd87fe','exact dummy config file')
    print(sp.check_output(['/usr/lib/xorg/Xorg','-version'],stderr=sp.STDOUT,text=True),flush=True)
    req(os.path.exists('/usr/lib/xorg/modules/drivers/dummy_drv.so'),'dummy Xorg driver unavailable')
    for k in ('DISPLAY','XAUTHORITY','WAYLAND_DISPLAY','WAYLAND_SOCKET'):os.environ.pop(k,None)
    # Fixed small display candidate range: never let Xorg scan an unbounded
    # range if the host denies binding. Never remove an existing lock/socket.
    import stat,resource
    def vacant(num):
        return not os.path.lexists(f'/tmp/.X{num}-lock') and not os.path.lexists(f'/tmp/.X11-unix/X{num}')
    candidates=[n for n in range(97,105) if vacant(n)]
    req(bool(candidates),'no vacant private display within bounded candidate range')
    num=candidates[0];display=':'+str(num)
    with tempfile.TemporaryDirectory(prefix='x11-owner-fence-') as td:
        t=Path(td);auth=t/'Xauthority';auth.touch(mode=0o600)
        cookie=sp.check_output(['mcookie'],text=True).strip()
        sp.run(['xauth','-f',str(auth),'add',display,'.',cookie],check=True)
        os.environ['XAUTHORITY']=str(auth)
        req(vacant(num),'private display became occupied before launch')
        def limit_output():
            resource.setrlimit(resource.RLIMIT_FSIZE,(2*1024*1024,2*1024*1024))
        with (t/'console.log').open('wb') as log:
            p=sp.Popen(['/usr/lib/xorg/Xorg',display,'-config',str(config),'-logfile',str(t/'Xorg.log'),
                '-auth',str(auth),'-nolisten','tcp','-noreset'],stdout=log,stderr=sp.STDOUT,
                start_new_session=True,preexec_fn=limit_output)
        try:
            lock=Path(f'/tmp/.X{num}-lock');sock=Path(f'/tmp/.X11-unix/X{num}')
            deadline=time.monotonic()+12
            ready=False
            while time.monotonic()<deadline and p.poll() is None:
                try:
                    ready=(lock.read_text().strip()==str(p.pid) and stat.S_ISSOCK(sock.lstat().st_mode)
                           and not sock.is_symlink())
                except FileNotFoundError:ready=False
                if ready:break
                time.sleep(.1)
            req(ready and p.poll() is None,('private Xorg startup failed',display,p.poll()))
            # Socket and lock belong to our fresh process; unique generated cookie
            # authenticates this connection. No arbitrary display probing.
            conn=None
            while time.monotonic()<deadline and p.poll() is None:
                conn=open_display(display.encode())
                if conn:break
                time.sleep(.1)
            req(bool(conn) and p.poll() is None,'private Xorg authenticated display not ready')
            close_display(conn)
            print('PRIVATE_XORG_DUMMY_READY',display,p.pid,flush=True)
            exercise(display)
        except BaseException:
            for name in ('console.log','Xorg.log'):
                path=t/name
                if path.is_file():
                    with path.open('rb') as f:
                        f.seek(max(0,path.stat().st_size-4096))
                        print('PRIVATE_XORG_TAIL',name,f.read(4096).decode(errors='replace'),flush=True)
            raise
        finally:
            if p.poll() is None:
                p.terminate()
                try:p.wait(timeout=5)
                except sp.TimeoutExpired:p.kill();p.wait(timeout=5)
            print('PRIVATE_XORG_EXIT',p.returncode,flush=True)
            # Only verify our display is gone; never unlink another process's
            # lock/socket. A failed cleanup is not a valid native result.
            req(vacant(num),'private display cleanup not established')
if __name__=='__main__':main()
