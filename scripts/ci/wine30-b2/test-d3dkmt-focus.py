#!/usr/bin/env python3
import tempfile
import unittest
from pathlib import Path
import d3dkmt_focus as target

class TraceTests(unittest.TestCase):
    def witness(self, values, status=258):
        root=Path(self.tmp.name)
        raw=root/"winetest.log";console=root/"winetest-console.log"
        prefix="win32u:d3dkmt start dlls/win32u/tests/d3dkmt.c\n"
        rows="".join(f"d3dkmt.c:{n}:5.123 {s}\n" for n,s in values)
        raw.write_text(prefix+rows+f"win32u:d3dkmt:0138 done ({status}) in 120s 60B\n")
        console.write_text("trace:d3dkmt:last operation\n")
        return raw,console
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
    def test_order_and_duplicate_helper_preserved(self):
        values=[(4202,"Test succeeded"),(5196,"Test marked todo")]+[
          (n,"Test succeeded") for n in (5866,5867,5868,5869,5870,5871,5872,4202,4204,4206,6479,6486)]
        row=target.landmarks(*self.witness(values,2))
        self.assertEqual([x["line"] for x in row["source_landmarks"]],
                         [5196,5866,5867,5868,5869,5870,5871,5872,4202,4204,4206,6479,6486])
        self.assertFalse(row["official_baseline"])
    def test_timeout_partial_teardown(self):
        row=target.landmarks(*self.witness([(5196,"Test marked todo"),
                    (5866,"Test succeeded"),(5871,"Test succeeded")]))
        self.assertEqual(row["raw_status"],258)
        self.assertEqual(row["source_landmarks"][-1]["line"],5871)
    def test_missing_instrumentation_rejected(self):
        with self.assertRaisesRegex(ValueError,"instrumentation"):
            target.landmarks(*self.witness([(5196,"Test marked todo")]))
    def test_missing_anchor_rejected(self):
        with self.assertRaisesRegex(ValueError,"anchor"):
            target.landmarks(*self.witness([(5866,"Test succeeded")]))
    def test_wrong_boundaries_rejected(self):
        raw,console=self.witness([(5196,"Test marked todo"),(5866,"Test succeeded")])
        raw.write_text(raw.read_text().replace("win32u:d3dkmt start","other:test start"))
        with self.assertRaisesRegex(ValueError,"boundary"):
            target.landmarks(raw,console)
if __name__=="__main__":
    unittest.main()
