#!/usr/bin/env python3
"""Actual reviewed generator controls; no fixture-supplied code execution."""
import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

path = Path(__file__).resolve().parent
script = path.parent / "check-generated.py" if path.name == "tests" else path / "check-generated.py"
repo = Path(os.environ.get("WINE29_TEST_REPO", script.parent.parent))
spec = importlib.util.spec_from_file_location("check_generated", script)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class TestGenerator(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "source"
        m.export_inputs(repo, self.root)
        # Normalize only the disposable fixture first. Real repository drift is advisory.
        m.audit(self.root)  # verifies the generator review pin before execution
        m.command(["/usr/bin/perl",m.GENERATOR],self.root,m.clean_env(self.root),15)

    def test_pristine_deterministic_current(self):
        report = m.audit(self.root)
        self.assertTrue(report["deterministic"])
        self.assertTrue(report["fixed_point"])
        self.assertTrue(all(x["before"] == x["generated"] for x in report["outputs"].values()))

    def test_protocol_input_changed(self):
        p = self.root / "server/protocol.def"
        p.write_bytes(p.read_bytes() + b"\n@REQ(generated_gate_fixture)\n    unsigned int flags;\n@END\n")
        result = m.audit(self.root)
        self.assertTrue(result["deterministic"])
        self.assertTrue(result["fixed_point"])
        self.assertTrue(all(x["before"] != x["generated"] for x in result["outputs"].values()))

    def test_stale_output(self):
        p = self.root / "server/request_handlers.h"
        p.write_bytes(p.read_bytes() + b"\n/* stale output */\n")
        report = m.audit(self.root)
        self.assertTrue(report["fixed_point"])
        self.assertEqual([n for n,x in report["outputs"].items() if x["before"] != x["generated"]],
                         ["server/request_handlers.h"])

    def test_error_names_scanned(self):
        p = self.root / "server/generated_gate_fixture.c"
        p.write_text("/* STATUS_GENERATED_GATE_FIXTURE */\n")
        report = m.audit(self.root)
        self.assertEqual([n for n,x in report["outputs"].items() if x["before"] != x["generated"]],
                         ["server/request_trace.h"])

    def test_unknown_generator_refused(self):
        p = self.root / "tools/make_requests"
        p.write_text('die "must not execute";')
        with self.assertRaisesRegex(m.AuditError, "unreviewed generator"):
            m.audit(self.root)

    def test_symlink_refused(self):
        p = self.root / "server/request_handlers.h"
        p.unlink()
        p.symlink_to(self.root / "server/protocol.def")
        with self.assertRaisesRegex(m.AuditError, "regular"):
            m.audit(self.root)

    def test_missing_output_refused(self):
        (self.root / "server/request_handlers.h").unlink()
        with self.assertRaisesRegex(m.AuditError, "regular"):
            m.audit(self.root)

    def test_invalid_input_is_tooling_error(self):
        p = self.root / "server/protocol.def"
        p.write_bytes(p.read_bytes() + b"\n@REQ(generated_gate_bad)\n@REQ(nested)\n")
        with self.assertRaises(m.AuditError):
            m.audit(self.root)

    def test_classifier_distinguishes_known_drift(self):
        a={"input_sha256":"1","generator_sha256":"2","deterministic":True,"fixed_point":True,
           "outputs":{"header":{"before":"3","generated":"4"}}}
        self.assertEqual(m.classify(a,a),"known-deterministic-drift")
        self.assertEqual(m.classify(a,a|{"input_sha256":"5"}),"new-deterministic-drift")
        self.assertEqual(m.classify(a|{"deterministic":False},a),"nondeterministic")
        self.assertEqual(m.classify(a|{"fixed_point":False},a),"not-idempotent")
        self.assertEqual(m.classify(a|{"outputs":{"header":{"before":"3","generated":"3"}}},a),"consistent")


if __name__=="__main__":
    unittest.main()
