#!/usr/bin/env python3
"""Assert Windows and XRandR mode transitions from the WSI probe's guest logs.

Usage: python3 check-wsi-modeset.py RESULTS
Results must have stock-default and stock-emulate case directories, each
containing probe.log, status, native-before.txt, native-during.txt,
native-after.txt, and native-pointer.txt. The fixed test geometry is the
documented 1280x1024 -> 640x480 Xorg dummy fixture, not arbitrary monitors.
"""
import argparse
import pathlib
import re
import sys
import unittest


ORIGINAL = "1280x1024"
TARGET = "640x480"
INJECTED = (200, 150)


def require(value, problem):
    if not value:
        raise ValueError(problem)


def validate(case, emulated):
    status = case["status"].splitlines()
    if "PROBE_EXIT=77" in status:
        raise ValueError("unsupported mode (skip, not pass)")
    require(status == ["PROBE_EXIT=0"], "probe did not exit cleanly")
    log = case["probe.log"].splitlines()
    expected = [
        ("BASE", r"BASE 1280x1024@\d+ bpp=32"),
        ("TARGET", r"TARGET 640x480"),
        ("SET_RC", r"SET_RC 0"),
        ("CURRENT", r"CURRENT 640x480"),
        ("READY", r"READY"),
        ("CLICK", r"CLICK win=" + ("100,59" if emulated else "200,150")),
        ("RESTORED", r"RESTORED 1280x1024"),
        ("SUMMARY", r"SUMMARY selected=1 notices=[1-9]\d* clicks=1 restore_rc=0 restored=1"),
    ]
    indices = []
    for prefix, regex in expected:
        matches = [(i, l) for i, l in enumerate(log) if l.split(" ", 1)[0] == prefix]
        require(len(matches) == 1 and re.fullmatch(regex, matches[0][1]), f"missing or invalid {prefix}: {matches}")
        indices.append(matches[0][0])
    require(indices == sorted(indices), "probe reported state or click out of order")
    events = [(i, l) for i, l in enumerate(log) if l.startswith("DISPLAYCHANGE ")]
    require(any(indices[1] < i < indices[4] and l == "DISPLAYCHANGE bpp=32 size=640x480"
                for i, l in events), "target DISPLAYCHANGE missing")
    require(any(indices[5] < i < indices[6] and l == "DISPLAYCHANGE bpp=32 size=1280x1024"
                for i, l in events), "restore DISPLAYCHANGE missing")
    for when, size in (("before", ORIGINAL), ("during", ORIGINAL if emulated else TARGET), ("after", ORIGINAL)):
        screen = case[f"native-{when}.txt"]
        require(bool(re.search(r"^DUMMY0 connected primary " + size + r"\+0\+0(?:\s|$)", screen, re.M)),
                f"native output at {when} did not match {size}")
    pointer = dict(line.split("=", 1) for line in case["native-pointer.txt"].splitlines() if "=" in line)
    require((pointer.get("X"), pointer.get("Y")) == tuple(map(str, INJECTED)), "unexpected test click location")


FILES = ("status", "probe.log", "native-before.txt", "native-during.txt",
         "native-after.txt", "native-pointer.txt")


class Fixtures(unittest.TestCase):
    """Synthetic parser fixtures, not Wine runtime evidence."""
    @staticmethod
    def control(emulated=True):
        native = lambda wh: f"DUMMY0 connected primary {wh}+0+0 0mm x 0mm\n"
        return {
            "status": "PROBE_EXIT=0\n",
            "probe.log": ("BASE 1280x1024@60 bpp=32\nTARGET 640x480\n"
                          "DISPLAYCHANGE bpp=32 size=640x480\nSET_RC 0\nCURRENT 640x480\nREADY\n"
                          f"CLICK win={'100,59' if emulated else '200,150'}\n"
                          "DISPLAYCHANGE bpp=32 size=1280x1024\nRESTORED 1280x1024\n"
                          "SUMMARY selected=1 notices=1 clicks=1 restore_rc=0 restored=1\n"),
            "native-before.txt": native(ORIGINAL),
            "native-during.txt": native(ORIGINAL if emulated else TARGET),
            "native-after.txt": native(ORIGINAL),
            "native-pointer.txt": "X=200\nY=150\nSCREEN=0\nWINDOW=1234\n",
        }

    def test_controls(self):
        for emulated in (False, True):
            validate(self.control(emulated), emulated)

    def test_native_leak(self):
        case = self.control()
        case["native-during.txt"] = self.control(False)["native-during.txt"]
        with self.assertRaisesRegex(ValueError, "during"):
            validate(case, True)

    def test_bad_coordinate(self):
        case = self.control()
        case["probe.log"] = case["probe.log"].replace("100,59", "100,75")
        with self.assertRaisesRegex(ValueError, "CLICK"):
            validate(case, True)

    def test_missing_restore_notice(self):
        case = self.control()
        case["probe.log"] = case["probe.log"].replace("DISPLAYCHANGE bpp=32 size=1280x1024\n", "")
        with self.assertRaisesRegex(ValueError, "restore DISPLAYCHANGE"):
            validate(case, True)

    def test_skip_is_not_a_pass(self):
        case = self.control()
        case["status"] = "PROBE_EXIT=77\n"
        with self.assertRaisesRegex(ValueError, "skip"):
            validate(case, True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=pathlib.Path, nargs="?")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return 0 if unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Fixtures)).wasSuccessful() else 1
    if args.results is None:
        parser.error("provide RESULTS or --self-test")
    failed = False
    for name, emulated in (("stock-default", False), ("stock-emulate", True)):
        try:
            validate({f: (args.results / name / f).read_text() for f in FILES}, emulated)
        except (OSError, ValueError) as err:
            failed = True
            print(f"FAIL {name}: {err}", file=sys.stderr)
        else:
            print(f"PASS {name}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
