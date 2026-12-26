#!/usr/bin/env python3
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "compare-winetest.py"
if not SCRIPT.exists():
    SCRIPT = HERE.parent / "compare-winetest.py"
spec = importlib.util.spec_from_file_location("compare", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
KEY = "user32:input"
OTHER = "dinput:hid"


def report():
    root = ET.Element("testsuites")
    for key in sorted(mod.EXPECTED):
        suite = ET.SubElement(root, "testsuite", name=key, tests="4", failures="0", skipped="0")
        ET.SubElement(suite, "testcase", classname=key, name="4 succeeding tests", assertions="4")
    return root


def suite(root, key=KEY):
    return root.find(f"testsuite[@name='{key}']")


def failure(root, key=KEY, msg="Test failed: bad input", line=123):
    node = suite(root, key)
    n = int(node.get("failures")) + 1
    node.set("failures", str(n))
    aggregate = node.find("testcase")
    aggregate.set("assertions", str(4-n))
    aggregate.set("name", f"{4-n} succeeding tests")
    case = ET.SubElement(node, "testcase", classname=key,
                         name=f"{key} input.c:{line} {msg}", assertions="1")
    ET.SubElement(case, "system-out").text = msg
    ET.SubElement(case, "failure")


class Cases(unittest.TestCase):
    def run_pair(self, a, b, ge=None):
        with tempfile.TemporaryDirectory() as tmp:
            args = []
            for name, obj in (("baseline", a), ("candidate", b), ("ge", ge)):
                if obj is None:
                    continue
                p = Path(tmp) / name
                p.write_bytes(ET.tostring(obj) if isinstance(obj, ET.Element) else obj)
                args += ["--" + name, str(p)]
            out = subprocess.run([sys.executable, str(SCRIPT), *args],
                                 check=False, capture_output=True, text=True)
            return out.returncode, json.loads(out.stdout)

    def test_clean(self):
        rc, data = self.run_pair(report(), report())
        self.assertEqual(rc, 0)
        self.assertFalse(data["provenance_verified"])

    def test_new(self):
        a, b = report(), report()
        failure(b)
        rc, data = self.run_pair(a, b)
        self.assertEqual((rc, data["new_failure_functions"]), (1, [KEY]))

    def test_existing_shifted_line(self):
        a, b = report(), report()
        failure(a, line=5)
        failure(b, line=17)
        self.assertEqual(self.run_pair(a, b)[0], 0)

    def test_same_suite_new_signature(self):
        a, b = report(), report()
        failure(a)
        failure(b, msg="Test failed: mi not set")
        rc, data = self.run_pair(a, b)
        self.assertEqual((rc, data["new_failure_functions"]), (1, [KEY]))
        self.assertIn("input.c Test failed: mi not set", data["new_failure_signatures"][KEY])

    def test_same_suite_count_growth(self):
        a, b = report(), report()
        failure(a)
        failure(b)
        failure(b, line=124)
        self.assertEqual(self.run_pair(a, b)[0], 1)

    def test_decreased_same_suite_assertions(self):
        a, b = report(), report()
        node = suite(b)
        node.set("tests", "3")
        aggregate = node.find("testcase")
        aggregate.set("assertions", "3")
        aggregate.set("name", "3 succeeding tests")
        rc, data = self.run_pair(a, b)
        self.assertEqual(rc, 2)
        self.assertIn(KEY, data["incomplete"]["candidate"])

    def test_unexpected_pass(self):
        a, b = report(), report()
        failure(a)
        rc, data = self.run_pair(a, b)
        self.assertEqual((rc, data["unexpected_pass_functions"]), (0, [KEY]))

    def test_todo_pass(self):
        a, b = report(), report()
        failure(b, msg="Test succeeded inside todo block: now fixed")
        rc, data = self.run_pair(a, b)
        self.assertEqual(rc, 1)
        self.assertIn(KEY, data["unexpected_todo_passes"]["candidate"])

    def test_ge_separate(self):
        a, b, ge = report(), report(), report()
        failure(b)
        failure(ge, key=OTHER)
        rc, data = self.run_pair(a, b, ge)
        self.assertEqual((rc, data["stack_fails_ge_passes"]), (1, [KEY]))

    def test_ge_reduced_coverage_not_pass(self):
        a, b, ge = report(), report(), report()
        failure(b)
        node = suite(ge)
        node.set("tests", "3")
        aggregate = node.find("testcase")
        aggregate.set("assertions", "3")
        aggregate.set("name", "3 succeeding tests")
        rc, data = self.run_pair(a, b, ge)
        self.assertEqual((rc, data["stack_fails_ge_passes"]), (1, []))
        self.assertIn(KEY, data["incomplete"]["ge"])

    def test_ge_incomplete(self):
        a, b, ge = report(), report(), report()
        failure(b)
        ge.remove(suite(ge))
        rc, data = self.run_pair(a, b, ge)
        self.assertEqual((rc, data["stack_fails_ge_passes"]), (1, []))
        self.assertIn(KEY, data["incomplete"]["ge"])

    def test_fail_closed(self):
        cases = {}
        b = report()
        b.remove(suite(b))
        cases["missing"] = b
        b = report()
        b.append(suite(b))
        cases["duplicate"] = b
        b = report()
        suite(b).set("skipped", "1")
        cases["skip"] = b
        b = report()
        suite(b).set("tests", "0")
        cases["zero"] = b
        b = report()
        suite(b).set("failures", "1")
        cases["missing failure line"] = b
        b = report()
        suite(b).set("tests", "5")
        cases["missing aggregate"] = b
        for outcome in ("timeout", "status 5", "output overflow"):
            b = report()
            case = ET.SubElement(suite(b), "testcase", classname=KEY,
                                 name=f"{KEY} {outcome}", assertions="4")
            ET.SubElement(case, "system-out").text = outcome
            ET.SubElement(case, "failure")
            cases[outcome] = b
        b = report()
        suite(b).find("testcase").set("classname", OTHER)
        cases["wrong name"] = b
        cases["truncated"] = b"<testsuites>"
        cases["DTD"] = b"<!DOCTYPE testsuites [<!ENTITY t 'bad'>]><testsuites/>"
        for label, b in cases.items():
            with self.subTest(label=label):
                self.assertEqual(self.run_pair(report(), b)[0], 2)
                self.assertEqual(self.run_pair(b, report())[0], 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
