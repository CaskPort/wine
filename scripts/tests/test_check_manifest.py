#!/usr/bin/env python3
"""Fixture tests for scripts/check-manifest.sh.

Builds minimal self-contained trees (a few Makefile.in files carrying
MODULE lines) so the tests run in milliseconds without a full Wine
checkout. Runnable directly (python3 scripts/tests/test_check_manifest.py)
or via pytest.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
SCRIPTS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHECK = os.path.join(SCRIPTS_DIR, "check-manifest.sh")

MAKEFILE_TMPL = "MODULE = {module}\n"


def write_makefile(root, rel, module):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(MAKEFILE_TMPL.format(module=module))


def run_check(root, baseline=None):
    cmd = ["bash", CHECK, "--root", root]
    if baseline is not None:
        cmd += ["--baseline", baseline]
    return subprocess.run(cmd, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True)


class CheckManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="check-manifest-fixture-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        write_makefile(self.tmp, "dlls/fixture_a/Makefile.in",
                       "fixture_a.dll")
        write_makefile(self.tmp, "programs/fixture_b/Makefile.in",
                       "fixture_b.exe")
        proc = run_check(self.tmp)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.baseline = os.path.join(self.tmp, "baseline.txt")
        with open(self.baseline, "w", encoding="utf-8",
                  newline="\n") as handle:
            handle.write(proc.stdout)

    def test_healthy_tree_passes(self):
        proc = run_check(self.tmp)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertIn("MANIFEST module=fixture_a.dll", proc.stdout)
        self.assertIn("MANIFEST module=fixture_b.exe", proc.stdout)
        self.assertIn("OK modules=2", proc.stdout)

    def test_baseline_match_passes(self):
        proc = run_check(self.tmp, baseline=self.baseline)
        self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
        self.assertIn("RESULT missing=0 extra=0", proc.stdout)

    def test_dropped_module_is_missing(self):
        shutil.rmtree(os.path.join(self.tmp, "dlls", "fixture_a"))
        proc = run_check(self.tmp, baseline=self.baseline)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("MISSING module=fixture_a.dll", proc.stdout)
        self.assertIn("RESULT missing=1 extra=0", proc.stdout)

    def test_added_module_is_advisory(self):
        write_makefile(self.tmp, "dlls/fixture_c/Makefile.in",
                       "fixture_c.dll")
        proc = run_check(self.tmp, baseline=self.baseline)
        self.assertEqual(proc.returncode, 0,
                         msg=proc.stdout + proc.stderr)
        self.assertIn("EXTRA module=fixture_c.dll", proc.stdout)
        self.assertIn("RESULT missing=0 extra=1", proc.stdout)

    def test_unreadable_root_errors(self):
        proc = run_check(os.path.join(self.tmp, "no-such-dir"))
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
