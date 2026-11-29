"""Unit tests for the Steam-input fixture probe; does not load libudev or touch /dev."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "probe", Path(__file__).with_name("probe-steaminput-fixture.py"))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class Tests(unittest.TestCase):
    def test_fixture_guard(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, {"UMOCKDEV_DIR": root}):
                with self.assertRaisesRegex(ValueError, "fixture is missing"):
                    probe.require_testbed()
                for syspath in (probe.BUS, probe.STEAM, probe.PAD):
                    Path(root, os.fsdecode(syspath).lstrip("/")).mkdir(parents=True)
                probe.require_testbed()
        with patch.dict(os.environ, {"UMOCKDEV_DIR": "/"}):
            with self.assertRaisesRegex(ValueError, "umockdev wrapper"):
                probe.require_testbed()

    def test_product_parsing(self):
        self.assertEqual(probe.parse_product(b"PRODUCT=3/28de/11ff/0\n"),
                         (3, 0x28DE, 0x11FF))
        self.assertEqual(probe.parse_product(b"DEVNAME=input0\nPRODUCT=3/45e/28e/0\n"),
                         (3, 0x045E, 0x028E))
        with self.assertRaisesRegex(ValueError, "no PRODUCT line"):
            probe.parse_product(b"DEVNAME=input0\n")
        with self.assertRaisesRegex(ValueError, "no uevent"):
            probe.parse_product(None)

    def test_scan_expectations(self):
        # Fake libudev that returns the two fixture event nodes in order.
        names = [probe.STEAM, probe.PAD]
        devnodes = {probe.STEAM: b"/dev/input/event0", probe.PAD: b"/dev/input/event1"}
        uevents = {probe.STEAM: b"PRODUCT=3/28de/11ff/0\n",
                   probe.PAD: b"PRODUCT=3/45e/28e/0\n"}

        class FakeLib:
            def __init__(self):
                self.i = 0
                self.current = None

            def udev_new(self):
                return object()

            def udev_unref(self, ctx):
                return None

            def udev_device_new_from_syspath(self, ctx, path):
                return object()

            def udev_device_get_devnode(self, dev):
                return devnodes[self.current]

            def udev_device_get_property_value(self, dev, name):
                return b"1"

            def udev_device_get_sysattr_value(self, dev, name):
                return uevents[self.current]

            def udev_device_get_parent_with_subsystem_devtype(self, dev, sub, devtype):
                return object()

            def udev_device_unref(self, dev):
                return None

            def udev_enumerate_new(self, ctx):
                return object()

            def udev_enumerate_unref(self, enumerator):
                return None

            def udev_enumerate_add_match_parent(self, enumerator, parent):
                return 0

            def udev_enumerate_add_match_subsystem(self, enumerator, sub):
                return 0

            def udev_enumerate_scan_devices(self, enumerator):
                return 0

            def udev_enumerate_get_list_entry(self, enumerator):
                return object() if self.i < len(names) else None

            def udev_list_entry_get_next(self, entry):
                self.i += 1
                return object() if self.i < len(names) else None

            def udev_list_entry_get_name(self, entry):
                self.current = names[self.i]
                return self.current

        with patch.object(probe, "require_testbed", return_value=None):
            with patch.object(probe, "libudev", return_value=FakeLib()):
                self.assertEqual(probe.main(), 0)

    def test_fixture_definition_is_synthetic_and_unique(self):
        fixture = Path(__file__).with_name("fixtures") / "steam-virtual.umockdev"
        blocks = fixture.read_text().strip().split("\n\n")
        records = []
        for block in blocks:
            rec = {}
            for line in block.splitlines():
                key, _, value = line.partition(": ")
                rec.setdefault(key, []).append(value)
            records.append(rec)
        self.assertEqual(len(records), 10)
        self.assertTrue(all(rec["P"][0].startswith("/devices/platform/caskport-ci-steam")
                            for rec in records))
        events = {rec["P"][0]: rec for rec in records if "N" in rec}
        self.assertEqual(set(events),
                         {"/devices/platform/caskport-ci-steam/usb1/1-1/1-1:1.0/input/input0/event0",
                          "/devices/platform/caskport-ci-steam/usb1/1-2/1-2:1.0/input/input1/event1"})
        self.assertEqual(events["/devices/platform/caskport-ci-steam/usb1/1-1/1-1:1.0/input/input0/event0"]["E"],
                         ["SUBSYSTEM=input", "DEVNAME=/dev/input/event0", "MAJOR=13", "MINOR=10",
                          "ID_INPUT=1", "ID_INPUT_JOYSTICK=1", "CASKPORT_TEST_DEVICE=steam"])
        usb = {rec["P"][0]: rec for rec in records if rec.get("E", [None])[0] == "SUBSYSTEM=usb"
               and "DEVTYPE=usb_device" in rec.get("E", [])}
        self.assertEqual(usb["/devices/platform/caskport-ci-steam/usb1/1-1"]["A"][:2],
                         ["idVendor=28de", "idProduct=11ff"])
        self.assertEqual(usb["/devices/platform/caskport-ci-steam/usb1/1-2"]["A"][:2],
                         ["idVendor=045e", "idProduct=028e"])
        inputs = {rec["P"][0]: rec for rec in records
                  if rec.get("E", [None])[0] == "SUBSYSTEM=input" and "A" in rec}
        self.assertIn("uevent=PRODUCT=3/28de/11ff/0",
                      inputs["/devices/platform/caskport-ci-steam/usb1/1-1/1-1:1.0/input/input0"]["A"])
        self.assertIn("uevent=PRODUCT=3/45e/28e/0",
                      inputs["/devices/platform/caskport-ci-steam/usb1/1-2/1-2:1.0/input/input1"]["A"])


    def test_verdict_matcher_uses_quoted_devnode(self):
        # debugstr_a(devnode) wraps the node in double quotes; an unquoted
        # pattern matches nothing even on a success log (dot, #49).
        # The patterns are read out of the probe script so this test pins
        # the script itself, not a copy of the strings.
        script = Path(__file__).with_name("run-steaminput-probe.sh").read_text()
        patterns = {}
        for name in ("detected_unset", "ignoring_unset", "deferring_unset"):
            m = __import__("re").search(
                rf"^{name}=\$\(count '([^']+)'", script, __import__("re").MULTILINE)
            self.assertIsNotNone(m, f"pattern for {name} not found in probe script")
            patterns[name] = m.group(1)
        samples = {
            "detected_unset": '00dc:trace:hid:udev_add_device evdev "/dev/input/event0": detected steam input virtual controller',
            "ignoring_unset": '00dc:trace:hid:udev_add_device evdev "/dev/input/event0": ignoring steam input virtual controller',
            "deferring_unset": '00dc:trace:hid:udev_add_device evdev "/dev/input/event1": deferring 045e:028e to a different backend',
        }
        for name, pattern in patterns.items():
            self.assertIn(pattern, samples[name],
                          f"{name} pattern does not match the real quoted log line")
            self.assertNotIn(pattern, samples[name].replace('"', ''),
                             f"{name} pattern must contain the debugstr_a quotes")
        self.assertIn("/dev/input/event0", patterns["detected_unset"])
        self.assertIn("/dev/input/event0", patterns["ignoring_unset"])
        self.assertIn("/dev/input/event1", patterns["deferring_unset"])


if __name__ == "__main__":
    unittest.main()
