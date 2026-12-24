#!/usr/bin/env python3
"""Independent native XI2/core/XTEST routing discriminator, no Wine code."""
import ctypes as C
import os,time,sys
from ctypes.util import find_library
from collections import Counter
L=C.c_long; U=C.c_ulong; I=C.c_int; UI=C.c_uint; P=C.c_void_p
D=C.c_void_p
def lib(n):return C.CDLL(find_library(n),use_errno=True)
x=lib('X11'); xi=lib('Xi'); xt=lib('Xtst')
def bind(obj,name,ret,args):
    f=getattr(obj,name);f.restype=ret;f.argtypes=args;return f
open_d=bind(x,'XOpenDisplay',D,[C.c_char_p])
close=bind(x,'XCloseDisplay',I,[D]); root=bind(x,'XDefaultRootWindow',U,[D])
sync=bind(x,'XSync',I,[D,I]); pending=bind(x,'XPending',I,[D])
queryext=bind(x,'XQueryExtension',I,[D,C.c_char_p,C.POINTER(I),C.POINTER(I),C.POINTER(I)])
version=bind(xi,'XIQueryVersion',I,[D,C.POINTER(I),C.POINTER(I)])
create=bind(x,'XCreateSimpleWindow',U,[D,U,I,I,UI,UI,UI,U,U])
select=bind(x,'XSelectInput',I,[D,U,L]);map_window=bind(x,'XMapWindow',I,[D,U])
focus=bind(x,'XSetInputFocus',I,[D,U,I,U]);getfocus=bind(x,'XGetInputFocus',I,[D,C.POINTER(U),C.POINTER(I)])
grab=bind(x,'XGrabPointer',I,[D,U,I,UI,I,I,U,U,U]);ungrab=bind(x,'XUngrabPointer',I,[D,U])
getmapping=bind(x,'XGetPointerMapping',I,[D,C.POINTER(C.c_ubyte),I])
setmapping=bind(x,'XSetPointerMapping',I,[D,C.POINTER(C.c_ubyte),I])
fakebutton=bind(xt,'XTestFakeButtonEvent',I,[D,UI,I,U])
fakemotion=bind(xt,'XTestFakeMotionEvent',I,[D,I,I,I,U])
class Mask(C.Structure):
    _fields_=[('deviceid',I),('mask_len',I),('mask',C.POINTER(C.c_ubyte))]
select_xi=bind(xi,'XISelectEvents',I,[D,U,C.POINTER(Mask),I])
class Cookie(C.Structure):
    _fields_=[('type',I),('serial',U),('send_event',I),('display',D),('extension',I),('evtype',I),('cookie',UI),('data',P)]
class Raw(C.Structure):
    _fields_=[('type',I),('serial',U),('send_event',I),('display',D),('extension',I),('evtype',I),('time',U),('deviceid',I),('sourceid',I),('detail',I),('flags',I)]
class Button(C.Structure):
    _fields_=[('type',I),('serial',U),('send_event',I),('display',D),('window',U),('root',U),('subwindow',U),('time',U),('x',I),('y',I),('x_root',I),('y_root',I),('state',UI),('button',UI),('same_screen',I)]
class Event(C.Union):
    _fields_=[('type',I),('cookie',Cookie),('button',Button),('pad',L*24)]
next_event=bind(x,'XNextEvent',I,[D,C.POINTER(Event)])
getdata=bind(x,'XGetEventData',I,[D,C.POINTER(Cookie)])
freedata=bind(x,'XFreeEventData',None,[D,C.POINTER(Cookie)])
# Named X constants per Xlib/XI2.
ButtonPress=4; ButtonRelease=5; GenericEvent=35; XI_RawButtonPress=15; XI_RawButtonRelease=16
button_mask=(1<<2)|(1<<3)
def actual_focus(d):
    w=U();r=I();getfocus(d,C.byref(w),C.byref(r));return w.value
def negotiated(d,minor):
    op=I();base=I();err=I()
    assert queryext(d,b'XInputExtension',C.byref(op),C.byref(base),C.byref(err))
    ma=I(2);mi=I(minor)
    assert version(d,C.byref(ma),C.byref(mi))==0
    return op.value,(ma.value,mi.value)
def raw_selection(d,enabled):
    mask=(C.c_ubyte*3)()
    if enabled:
        for n in (XI_RawButtonPress,XI_RawButtonRelease):mask[n//8]|=1<<(n%8)
    m=Mask(1,len(mask),mask) # XIAllMasterDevices
    assert select_xi(d,root(d),C.byref(m),1)==0
    sync(d,0)
def read(d,opcode,core=False):
    results=[]
    sync(d,0)
    while pending(d):
        e=Event();next_event(d,C.byref(e))
        if e.type==GenericEvent and e.cookie.extension==opcode:
            assert getdata(d,C.byref(e.cookie))
            try:
                if e.cookie.evtype in (15,16):
                    r=C.cast(e.cookie.data,C.POINTER(Raw)).contents
                    assert r.send_event==0 and r.deviceid>0 and r.sourceid>0
                    results.append(('down' if r.evtype==15 else 'up',r.detail,r.sourceid,r.time))
            finally:freedata(d,C.byref(e.cookie))
        elif core and e.type in (4,5):
            b=e.button
            assert b.send_event==0
            results.append(('down' if b.type==4 else 'up',b.button,b.window,b.time))
    return results
def pairs(rows,n):
    assert [(r[0]) for r in rows]==['down','up']*n,rows
    assert len(rows)==2*n
def main():
    assert os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted'
    assert os.environ.get('DISPLAY','').startswith(':') and os.path.isfile(os.environ.get('XAUTHORITY',''))
    a,b,c,d=[open_d(None) for _ in range(4)]
    assert all((a,b,c,d))
    old_mapping=None
    try:
        op,v=negotiated(a,2);op20,v20=negotiated(b,0)
        print('XI2_VERSION',v,'COMPAT_CLIENT',v20)
        assert v>=(2,1)
        raw_selection(a,True);raw_selection(b,True)
        wa=create(c,root(c),30,40,300,300,0,0,0)
        wb=create(c,root(c),450,40,300,300,0,0,0)
        assert wa and wb and wa!=wb
        for w in (wa,wb):select(c,w,button_mask);map_window(c,w)
        sync(c,0);focus(c,wa,1,0);sync(c,0);assert actual_focus(c)==wa
        def inject_pair(label,target,xy,logical=1,newfocus=None,raw_required=True):
            assert fakemotion(d,-1,*xy,0);sync(d,0)
            pre=actual_focus(c)
            assert fakebutton(d,1,1,0);sync(d,0);time.sleep(.1)
            core_down=read(c,op,True);assert len(core_down)==1 and core_down[0][:3]==('down',logical,target),core_down
            raw_down=read(a,op);old_down=read(b,op20)
            if newfocus is not None:
                focus(c,newfocus,1,0);sync(c,0);assert actual_focus(c)==newfocus
            assert fakebutton(d,1,0,0);sync(d,0);time.sleep(.1)
            core_up=read(c,op,True);assert len(core_up)==1 and core_up[0][:3]==('up',logical,target),core_up
            raw=raw_down+read(a,op);compat=old_down+read(b,op20)
            core=core_down+core_up
            if raw_required:
                pairs(raw,1)
                assert [r[3] for r in raw]==[r[3] for r in core],(raw,core)
                assert len({r[2] for r in raw})==1
            else:assert not raw,raw
            print('CASE',label,'focus',pre,actual_focus(c),'raw21',raw,'raw20',compat,'core',core,flush=True)
            return raw,core
        inject_pair('foreground',wa,(120,120))
        # No focus change: native click while other client has focus.
        inject_pair('unfocused',wb,(550,120))
        # Explicit controlled focus switch between down and up. Not a Wine or WM claim.
        inject_pair('click-focus-transition',wb,(550,120),newfocus=wb)
        # Active core grab by a different connection: root observer must still get both raw edges.
        assert grab(c,wb,0,button_mask,1,1,0,0,0)==0
        sync(c,0)
        inject_pair('active-core-grab',wb,(120,120))
        ungrab(c,0);sync(c,0)
        # Nonidentity mapping: prove whether raw details are physical or mapped.
        m=(C.c_ubyte*256)();n=getmapping(d,m,len(m));assert 3<=n<=256
        old_mapping=bytes(m[:n]);m[0],m[2]=m[2],m[0]
        assert setmapping(d,m,n)==0;sync(d,0)
        inject_pair('remapped-pointer',wb,(550,120),logical=old_mapping[2])
        restore=(C.c_ubyte*n).from_buffer_copy(old_mapping)
        assert setmapping(d,restore,n)==0;sync(d,0);old_mapping=None
        raw_selection(a,False)
        inject_pair('root-listener-off',wb,(550,120),raw_required=False)
        raw_selection(a,True)
        inject_pair('root-listener-restored',wb,(550,120))
        print('NATIVE_XI2_CORE_PROTOCOL_PASS')
    finally:
        if old_mapping is not None:
            restore=(C.c_ubyte*len(old_mapping)).from_buffer_copy(old_mapping)
            setmapping(d,restore,len(old_mapping));sync(d,0)
        for p in (a,b,c,d):close(p)
if __name__=='__main__':main()
