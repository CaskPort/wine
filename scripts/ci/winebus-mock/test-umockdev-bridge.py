"""Synthetic matcher/guard tests only; does not load libudev or touch /dev."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "probe", Path(__file__).with_name("probe-umockdev-enumeration.py"))
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class Tests(unittest.TestCase):
    def test_fixture_guard(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.dict(os.environ, {"UMOCKDEV_DIR": root}):
                with self.assertRaisesRegex(ValueError, "fixture is missing"):
                    probe.require_testbed()
                for syspath in (probe.PAD, probe.NONPAD):
                    Path(root, os.fsdecode(syspath).lstrip("/")).mkdir(parents=True)
                probe.require_testbed()
        with patch.dict(os.environ, {"UMOCKDEV_DIR": "/"}):
            with self.assertRaisesRegex(ValueError, "umockdev wrapper"):
                probe.require_testbed()

    def test_positive_and_negative_controls(self):
        pad_only = {probe.PAD: probe.EXPECTED[probe.PAD]}
        with patch.object(probe, "scan", side_effect=[probe.EXPECTED, pad_only]):
            probe.checks(None, None, None)
        with patch.object(probe, "scan", side_effect=[probe.EXPECTED, probe.EXPECTED]):
            with self.assertRaisesRegex(ValueError, "exclude the non-pad"):
                probe.checks(None, None, None)
        with patch.object(probe, "scan", side_effect=[{}, {}]):
            with self.assertRaisesRegex(ValueError, "see both"):
                probe.checks(None, None, None)

    def test_fixture_definition_is_synthetic_and_unique(self):
        fixture = Path(__file__).with_name("fixtures") / "synthetic-evdev.umockdev"
        records = [dict(zip((s[:1] for s in block.splitlines()),
                            (s[3:] for s in block.splitlines())))
                   for block in fixture.read_text().strip().split("\n\n")]
        self.assertEqual(len(records), 5)
        self.assertEqual({rec["P"] for rec in records if "N" in rec},
                         {os.fsdecode(probe.PAD[4:]), os.fsdecode(probe.NONPAD[4:])})
        self.assertTrue(all(rec["P"].startswith("/devices/platform/caskport-ci-evdev")
                            for rec in records))


if __name__ == "__main__":
    unittest.main()
