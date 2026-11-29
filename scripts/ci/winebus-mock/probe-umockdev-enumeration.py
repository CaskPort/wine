#!/usr/bin/env python3
"""Enumerate only synthetic evdev-advertised fixtures via libudev."""
import ctypes as c
import os
from pathlib import Path
import sys

BUS = b"/sys/devices/platform/caskport-ci-evdev"
PAD = BUS + b"/input/input9292/event9292"
NONPAD = BUS + b"/input/input9293/event9293"
EXPECTED = {PAD: (b"/dev/input/event9292", b"pad", b"1"),
            NONPAD: (b"/dev/input/event9293", b"nonpad", None)}


def libudev():
    lib = c.CDLL("libudev.so.1", use_errno=True)
    ptr, string, integer = c.c_void_p, c.c_char_p, c.c_int
    for name, result, args in [
        ("udev_new", ptr, ()), ("udev_unref", ptr, (ptr,)),
        ("udev_device_new_from_syspath", ptr, (ptr, string)),
        ("udev_device_get_devnode", string, (ptr,)),
        ("udev_device_get_property_value", string, (ptr, string)),
        ("udev_device_unref", ptr, (ptr,)),
        ("udev_enumerate_new", ptr, (ptr,)), ("udev_enumerate_unref", ptr, (ptr,)),
        ("udev_enumerate_add_match_parent", integer, (ptr, ptr)),
        ("udev_enumerate_add_match_subsystem", integer, (ptr, string)),
        ("udev_enumerate_add_match_property", integer, (ptr, string, string)),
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
    # Use the explicitly mounted testbed as a guard, not /sys or /dev on host.
    for syspath in (BUS, PAD, NONPAD):
        node = Path(root, os.fsdecode(syspath).lstrip("/"))
        if not node.is_dir():
            raise ValueError("expected synthetic sysfs fixture is missing")


def scan(lib, ctx, parent, joystick=False):
    enumerator = lib.udev_enumerate_new(ctx)
    if not enumerator:
        raise ValueError("udev_enumerate_new failed")
    try:
        operations = [
            ("parent", lib.udev_enumerate_add_match_parent(enumerator, parent)),
            ("subsystem", lib.udev_enumerate_add_match_subsystem(enumerator, b"input")),
        ]
        if joystick:
            operations.append(("property", lib.udev_enumerate_add_match_property(
                enumerator, b"ID_INPUT_JOYSTICK", b"1")))
        for name, rc in operations:
            if rc < 0:
                raise ValueError(f"could not set {name} match: {rc}")
        rc = lib.udev_enumerate_scan_devices(enumerator)
        if rc < 0:
            raise ValueError(f"fixture udev scan failed: {rc}")
        out = {}
        entry = lib.udev_enumerate_get_list_entry(enumerator)
        while entry:
            path = lib.udev_list_entry_get_name(entry)
            if not path or not path.startswith(BUS + b"/"):
                # Never resolve or collect data from an unexpected identity.
                raise ValueError("enumerator escaped the fixture tree")
            if path in EXPECTED:
                if path in out:
                    raise ValueError("repeated fixture identity")
                dev = lib.udev_device_new_from_syspath(ctx, path)
                if not dev:
                    raise ValueError("could not resolve returned synthetic event node")
                try:
                    out[path] = (lib.udev_device_get_devnode(dev),
                                 lib.udev_device_get_property_value(dev, b"CASKPORT_TEST_DEVICE"),
                                 lib.udev_device_get_property_value(dev, b"ID_INPUT_JOYSTICK"))
                finally:
                    lib.udev_device_unref(dev)
            elif path.rsplit(b"/", 1)[-1].startswith(b"event"):
                raise ValueError("unexpected event fixture")
            entry = lib.udev_list_entry_get_next(entry)
        return out
    finally:
        lib.udev_enumerate_unref(enumerator)


def checks(lib, ctx, parent):
    if scan(lib, ctx, parent) != EXPECTED:
        raise ValueError("control scan must see both exact synthetic event devices")
    if scan(lib, ctx, parent, joystick=True) != {PAD: EXPECTED[PAD]}:
        raise ValueError("joystick scan must find the pad and exclude the non-pad")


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
                checks(lib, ctx, parent)
            finally:
                lib.udev_device_unref(parent)
        finally:
            lib.udev_unref(ctx)
    except (OSError, ValueError) as exc:
        print(f"UMOCKDEV_BRIDGE status=FAIL reason={exc}")
        return 1
    print("UMOCKDEV_BRIDGE status=PASS control_both=2 joystick_positive=1 non_joystick_excluded=1")
    return 0


if __name__ == "__main__":
    sys.exit(main())
