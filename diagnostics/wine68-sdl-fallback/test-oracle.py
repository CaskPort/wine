#!/usr/bin/env python3
import oracle

def log(abi, mode):
    rows=[f"0020:trace:hid:bus_main_thread L\"SDL\" main loop started",
          "0030:trace:hid:build_initial_deviceset_direct Initial enumeration of /dev/hidraw*",
          "0030:trace:hid:bus_main_thread L\"UDEV\" main loop started",
          f"SDL_WINE_PE{abi}_STARTED","SDL_WINE_EXIT_OK"]
    if mode=="failed":
        rows[1:1]=['0020:warn:hid:sdl_bus_init could not find symbol SDL_GetError',
                   '0020:warn:hid:bus_main_thread L"SDL" bus init returned status 0xc0000001',
                   '0030:trace:hid:build_initial_deviceset_direct Initial enumeration of /dev/input/event*',
                   '0030:trace:hid:udev_add_device evdev "/dev/input/event0": detected steam input virtual controller',
                   '0030:trace:hid:udev_add_device evdev "/dev/input/event1": deferring normal']
    return "\n".join(rows)+"\n"

def loader(mode): return "LOADER_POSITIVE_CONTROL PASS" if mode=="normal" else "LOADER_NEGATIVE_CONTROL PASS"
def check(text,rc,ld,abi,mode,expected):
    try: oracle.classify(text,rc,ld,abi,mode); answer=True
    except (ValueError,StopIteration): answer=False
    assert answer==expected, (abi,mode,expected,text)
for abi in (32,64):
    for mode in ("normal","failed"):
        l=log(abi,mode); d=loader(mode)
        check(l,0,d,abi,mode,True)
        check(l,1,d,abi,mode,False)
        check(l.replace(f'PE{abi}_','PE99_'),0,d,abi,mode,False)
        check(l,0,"",abi,mode,False)
        check(l.replace('L"UDEV" main loop started','L"UDEV" bus init returned status 0xc0000001'),0,d,abi,mode,False)
        check(l.replace('Initial enumeration of /dev/hidraw*',''),0,d,abi,mode,False)
        if mode=="normal":
            check(l+'0030:trace:hid:build_initial_deviceset_direct Initial enumeration of /dev/input/event*\n',0,d,abi,mode,False)
        else:
            for token in ['SDL_GetError','status 0xc0000001','/dev/input/event*','detected steam input virtual controller','deferring normal']:
                check(l.replace(token,'MISSING'),0,d,abi,mode,False)
            check(l.replace('trace:hid:udev_add_device','trace:wrong:udev_add_device'),0,d,abi,mode,False)
print("SDL_FALLBACK_ORACLE_SELFTEST_PASS positive4 + negative34")
