#!/usr/bin/env python3
"""One synthetic libudev/inotify testbed, no real device or Windows HID claim."""
import ctypes as C
import json
import os
from pathlib import Path
import re
import select
import struct
import subprocess as sp
import sys
import time

BASE = Path(__file__).resolve().parent.parent / "wine68-sdl-fallback"
sys.path.insert(0, str(BASE))
from precheck import libudev, scan, EXPECTED, BUS, STEAM, PAD


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def api(lib, name, result, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = result, args
    return f


class Fixture:
    def __init__(self):
        self.lib = C.CDLL("libumockdev.so.0")
        self.g = C.CDLL("libgobject-2.0.so.0")
        P, S, I = C.c_void_p, C.c_char_p, C.c_int
        self.new = api(self.lib,"umockdev_testbed_new",P)
        self.get_root = api(self.lib,"umockdev_testbed_get_root_dir",S,P)
        self.add = api(self.lib,"umockdev_testbed_add_from_string",I,P,S,C.POINTER(P))
        self.remove = api(self.lib,"umockdev_testbed_remove_device",None,P,S)
        self.uevent = api(self.lib,"umockdev_testbed_uevent",None,P,S,S)
        self.unref = api(self.g,"g_object_unref",None,P)
        self.bed = self.new()
        require(self.bed,"testbed unavailable")
        self.root = Path(os.fsdecode(self.get_root(self.bed))).resolve()
        require(self.root.is_dir() and self.root.name.startswith("umockdev."),"not private testbed")
        os.environ["UMOCKDEV_DIR"] = str(self.root)
        fixture = (BASE / "fixture.umockdev").read_bytes().strip().split(b"\n\n")
        leaf = [block for block in fixture if block.splitlines()[0] == b"P: "+STEAM[4:]]
        require(len(leaf)==1,"exact Steam fixture leaf missing")
        self.leaf = leaf[0]+b"\n\n"
        self.add_bytes(b"\n\n".join(block for block in fixture if block not in leaf)+b"\n\n")
        self.u = libudev()
        self.ctx = self.u.udev_new()
        require(self.ctx,"udev unavailable")
        for name,res,args in [("udev_monitor_new_from_netlink",P,(P,S)),("udev_monitor_enable_receiving",I,(P,)),
                ("udev_monitor_get_fd",I,(P,)),("udev_monitor_filter_add_match_subsystem_devtype",I,(P,S,S)),
                ("udev_monitor_receive_device",P,(P,)),("udev_monitor_unref",P,(P,)),
                ("udev_device_get_syspath",S,(P,)),("udev_device_get_action",S,(P,))]:
            api(self.u,name,res,*args)
        self.mon = self.u.udev_monitor_new_from_netlink(self.ctx,b"udev")
        require(self.mon and self.u.udev_monitor_filter_add_match_subsystem_devtype(self.mon,b"input",None)==0
                and self.u.udev_monitor_enable_receiving(self.mon)==0,"native udev monitor failed")
        self.fd = self.u.udev_monitor_get_fd(self.mon)
        require(self.fd >= 0,"native monitor fd invalid")
        libc=C.CDLL(None,use_errno=True)
        init=api(libc,"inotify_init1",I,I)
        watch=api(libc,"inotify_add_watch",I,I,S,C.c_uint32)
        self.ifd=init(os.O_NONBLOCK|os.O_CLOEXEC)
        require(self.ifd>=0,"native inotify unavailable")
        self.wd=watch(self.ifd,b"/dev/input",0x100|0x200)
        require(self.wd>=0,"native watch failed")
        self.validate(False)

    def add_bytes(self, data):
        error=C.c_void_p()
        require(self.add(self.bed,data,C.byref(error)) and not error.value,"fixture add failed")

    def validate(self,present):
        expected={PAD:EXPECTED[PAD]}
        if present: expected[STEAM]=EXPECTED[STEAM]
        parent=self.u.udev_device_new_from_syspath(self.ctx,BUS)
        require(parent,"fixture parent absent")
        try: require(scan(self.u,self.ctx,parent)==expected,"native ID mismatch")
        finally: self.u.udev_device_unref(parent)
        expect={"event1","event0"} if present else {"event1"}
        require({p.name for p in Path("/dev/input").glob("event*")}==expect,"nonfixture device visible")
        require({p.name for p in (self.root/"dev/input").glob("event*")}==expect,"testbed node set mismatch")
        require(not list(Path("/dev").glob("hidraw*")),"unexpected hidraw")

    def event(self,action):
        if action=="add": self.add_bytes(self.leaf)
        elif action=="remove":
            self.uevent(self.bed,STEAM,b"remove")
            self.remove(self.bed,STEAM)
        else: raise RuntimeError("invalid action")
        deadline=time.monotonic()+5
        seen_udev=seen_inotify=False
        while not (seen_udev and seen_inotify):
            remain=deadline-time.monotonic()
            require(remain>0,"native udev or inotify event timeout")
            fds,_,_=select.select([self.fd,self.ifd],[],[],remain)
            if self.fd in fds:
                dev=self.u.udev_monitor_receive_device(self.mon)
                require(dev,"native monitor receive failed")
                try:
                    actual=(self.u.udev_device_get_action(dev),self.u.udev_device_get_syspath(dev),self.u.udev_device_get_devnode(dev))
                    require(actual==(action.encode(),STEAM,b"/dev/input/event0"),f"unexpected native action {actual!r}")
                    require(not seen_udev,"duplicate native action")
                    seen_udev=True
                finally: self.u.udev_device_unref(dev)
            if self.ifd in fds:
                data=os.read(self.ifd,65536)
                while data:
                    wd,mask,cookie,n=struct.unpack_from("iIII",data)
                    require(len(data)>=16+n,"short inotify data")
                    name=data[16:16+n].split(b"\0",1)[0];data=data[16+n:]
                    require(wd==self.wd and name==b"event0" and mask==(0x100 if action=="add" else 0x200),"wrong native inotify event")
                    require(not seen_inotify,"duplicate inotify event")
                    seen_inotify=True
        self.validate(action=="add")
        return {"action":action,"syspath":os.fsdecode(STEAM),"devnode":"/dev/input/event0","udev":True,"inotify":True,"present":action=="add"}

    def close(self):
        os.close(self.ifd);self.u.udev_monitor_unref(self.mon);self.u.udev_unref(self.ctx)
        self.unref(self.bed);os.environ.pop("UMOCKDEV_DIR",None)


def main():
    bed=Fixture()
    try:
        print(json.dumps({"startup":"PAD_ONLY"}),flush=True)
        for action in ("add","remove","add"):
            print(json.dumps(bed.event(action)),flush=True)
    finally: bed.close()

if __name__=="__main__": main()
