#!/usr/bin/env python3
"""Scope: native SDL init and direct libudev filter; not evdev ioctl or Windows enumeration."""
import json, pathlib, re, sys

def require(ok, message):
    if not ok:
        raise ValueError(message)

def classify(log, rc, loader, abi, mode):
    require(rc == 0, "Wine probe failed or timed out")
    require(abi in (32,64) and mode in ("normal","failed"), "unknown lane")
    require(log.splitlines().count(f"SDL_WINE_PE{abi}_STARTED") == 1 and
            log.splitlines().count("SDL_WINE_EXIT_OK") == 1 and
            f"SDL_WINE_PE{96-abi}_STARTED" not in log, "actual PE marker missing/wrong ABI")
    # Match function and debug channel, not unrelated SDL text.
    lines=[l for l in log.splitlines() if "trace:hid:" in l or "warn:hid:" in l or "err:hid:" in l]
    def count(token): return sum(token in l for l in lines)
    def one(token): require(count(token)==1,f"expected once: {token}")
    def zero(token): require(count(token)==0,f"unexpected: {token}")
    one('bus_main_thread L"SDL" main loop started')
    one('bus_main_thread L"UDEV" main loop started')
    zero('bus_main_thread L"UDEV" bus init returned status')
    one("build_initial_deviceset_direct Initial enumeration of /dev/hidraw*")
    scan="build_initial_deviceset_direct Initial enumeration of /dev/input/event*"
    steam='evdev "/dev/input/event0": detected steam input virtual controller'
    ignored='evdev "/dev/input/event0": ignoring steam input virtual controller'
    pad='evdev "/dev/input/event1": deferring'
    zero(ignored)
    if mode=="normal":
        require("LOADER_POSITIVE_CONTROL PASS" in loader,"real system SDL control absent")
        zero('bus_main_thread L"SDL" bus init returned status')
        zero('sdl_bus_init could not find symbol')
        zero(scan); zero(steam); zero(pad)
    else:
        require("LOADER_NEGATIVE_CONTROL PASS" in loader,"private failing SDL control absent")
        one("sdl_bus_init could not find symbol SDL_GetError")
        one('bus_main_thread L"SDL" bus init returned status 0xc0000001')
        one(scan); one(steam); one(pad)
        # Same UDEV path continues after the intentional SDL failure.
        require(next(i for i,l in enumerate(lines) if "could not find symbol SDL_GetError" in l) <
                next(i for i,l in enumerate(lines) if scan in l), "SDL failure was not before fallback")
    return {"abi":abi,"mode":mode,"status":"pass","sdl_init":"success" if mode=="normal" else "STATUS_UNSUCCESSFUL",
            "direct_hidraw_scan":True,"direct_evdev_scan":mode=="failed",
            "steam_filter_reached":mode=="failed","ordinary_pad_deferred":mode=="failed",
            "scope":"actual Wine SDL initialization/direct scan/filter only"}

def main():
    root=pathlib.Path(sys.argv[1])
    rows=[]
    try:
        for abi in (32,64):
            for mode in ("normal","failed"):
                p=root/f"pe{abi}-{mode}"
                rows.append(classify((p/"wine.log").read_text(errors="replace").replace("\r",""),
                                     int((p/"exit.txt").read_text()),(p/"loader.log").read_text(),abi,mode))
    except (ValueError,OSError,StopIteration) as e:
        print(f"SDL_FALLBACK_FAIL {e}")
        return 1
    (root/"result.json").write_text(json.dumps(rows,indent=2)+"\n")
    print("SDL_FALLBACK_PASS PE32 PE64 actual SDL success and forced symbol-failure direct scan")
    return 0

if __name__=="__main__": sys.exit(main())
