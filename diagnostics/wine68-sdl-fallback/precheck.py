#!/usr/bin/env python3
"""Check the synthetic Steam-virtual-controller fixture is visible via libudev.

Runs only under umockdev-run with scripts/ci/winebus-mock/fixtures/steam-virtual.umockdev.
Confirms, before any Wine run, that libudev sees both event nodes and that each
input parent carries the PRODUCT line winebus uses to fill desc.vid/desc.pid:
  steam pad: PRODUCT=3/28de/11ff/0, devnode /dev/input/event0
  normal pad: PRODUCT=3/45e/28e/0, devnode /dev/input/event1
"""
import ctypes as c
import os
from pathlib import Path
import re
import sys

BUS = b"/sys/devices/platform/caskport-ci-steam"
STEAM = BUS + b"/usb1/1-1/1-1:1.0/input/input0/event0"
PAD = BUS + b"/usb1/1-2/1-2:1.0/input/input1/event1"
EXPECTED = {
    STEAM: (0x28DE, 0x11FF, b"/dev/input/event0"),
    PAD: (0x045E, 0x028E, b"/dev/input/event1"),
}
PRODUCT_RE = re.compile(rb"PRODUCT=([0-9a-fA-F]+)/([0-9a-fA-F]+)/([0-9a-fA-F]+)/")


def libudev():
    lib = c.CDLL("libudev.so.1", use_errno=True)
    ptr, string, integer = c.c_void_p, c.c_char_p, c.c_int
    for name, result, args in [
        ("udev_new", ptr, ()),
        ("udev_unref", ptr, (ptr,)),
        ("udev_device_new_from_syspath", ptr, (ptr, string)),
        ("udev_device_get_devnode", string, (ptr,)),
        ("udev_device_get_property_value", string, (ptr, string)),
        ("udev_device_get_sysattr_value", string, (ptr, string)),
        ("udev_device_get_parent_with_subsystem_devtype", ptr, (ptr, string, string)),
        ("udev_device_unref", ptr, (ptr,)),
        ("udev_enumerate_new", ptr, ()),
        ("udev_enumerate_unref", ptr, (ptr,)),
        ("udev_enumerate_add_match_parent", integer, (ptr, ptr)),
        ("udev_enumerate_add_match_subsystem", integer, (ptr, string)),
        ("udev_enumerate_scan_devices", integer, (ptr,)),
        ("udev_enumerate_get_list_entry", ptr, (ptr,)),
        ("udev_list_entry_get_next", ptr, (ptr,)),
        ("udev_list_entry_get_name", string, (ptr,)),
    ]:
        f = getattr(lib, name)
        f.restype, f.argtypes = result, args
    return lib


def require_testbed():
    root = os.environ.get("UMOCKDEV_DIR")
    if not root or not Path(root).is_absolute() or Path(root).resolve() == Path("/"):
        raise ValueError("run only from the umockdev wrapper with this fixture")
    # Direct path visibility is independently constrained before Wine.
    if {n for n in os.listdir("/dev/input") if n.startswith("event")} != {"event0","event1"}:
        raise ValueError("direct mock event node set differs")
    if any(n.startswith("hidraw") for n in os.listdir("/dev")):
        raise ValueError("unexpected hidraw outside this fixture")
    for syspath in (BUS, STEAM, PAD):
        node = Path(root, os.fsdecode(syspath).lstrip("/"))
        if not node.is_dir():
            raise ValueError("expected synthetic sysfs fixture is missing")


def parse_product(uevent):
    if not uevent:
        raise ValueError("input parent has no uevent attribute")
    match = PRODUCT_RE.search(uevent)
    if not match:
        raise ValueError(f"uevent has no PRODUCT line: {uevent!r}")
    bus, vid, pid = (int(group, 16) for group in match.groups())
    return bus, vid, pid


def scan(lib, ctx, parent):
    enumerator = lib.udev_enumerate_new(ctx)
    if not enumerator:
        raise ValueError("udev_enumerate_new failed")
    try:
        if lib.udev_enumerate_add_match_parent(enumerator, parent) < 0:
            raise ValueError("could not set parent match")
        if lib.udev_enumerate_add_match_subsystem(enumerator, b"input") < 0:
            raise ValueError("could not set subsystem match")
        if lib.udev_enumerate_scan_devices(enumerator) < 0:
            raise ValueError("fixture udev scan failed")
        out = {}
        entry = lib.udev_enumerate_get_list_entry(enumerator)
        while entry:
            path = lib.udev_list_entry_get_name(entry)
            if not path or not path.startswith(BUS + b"/"):
                raise ValueError("enumerator escaped the fixture tree")
            if path in EXPECTED:
                if path in out:
                    raise ValueError("repeated fixture identity")
                dev = lib.udev_device_new_from_syspath(ctx, path)
                if not dev:
                    raise ValueError("could not resolve returned synthetic event node")
                try:
                    parent_input = lib.udev_device_get_parent_with_subsystem_devtype(
                        dev, b"input", None)
                    if not parent_input:
                        raise ValueError("event node has no input parent")
                    uevent = lib.udev_device_get_sysattr_value(parent_input, b"uevent")
                    bus, vid, pid = parse_product(uevent)
                    out[path] = (vid, pid, lib.udev_device_get_devnode(dev))
                finally:
                    lib.udev_device_unref(dev)
            elif path.rsplit(b"/", 1)[-1].startswith(b"event"):
                raise ValueError("unexpected event fixture")
            entry = lib.udev_list_entry_get_next(entry)
        return out
    finally:
        lib.udev_enumerate_unref(enumerator)


def main():
    try:
        require_testbed()
        lib = libudev()
        ctx = lib.udev_new()
        if not ctx:
            raise ValueError("udev_new failed")
        try:
            parent = lib.udev_device_new_from_syspath(ctx, BUS)
            if not parent:
                raise ValueError("mock fixture parent lookup failed")
            try:
                if lib.udev_device_get_property_value(parent, b"CASKPORT_TEST_BUS") != b"1":
                    raise ValueError("mock fixture parent marker absent")
                found = scan(lib, ctx, parent)
                if found != EXPECTED:
                    raise ValueError(f"fixture scan mismatch: {found!r} != {EXPECTED!r}")
            finally:
                lib.udev_device_unref(parent)
        finally:
            lib.udev_unref(ctx)
    except (OSError, ValueError) as exc:
        print(f"STEAMINPUT_FIXTURE status=FAIL reason={exc}")
        return 1
    print("STEAMINPUT_FIXTURE status=PASS steam=1 pad=1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
