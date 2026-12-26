#!/usr/bin/env python3
"""Scope and pin controls; no fake runtime evidence."""
import copy,json,tempfile,unittest
from pathlib import Path
import focus,runtime,partial

class Cases(unittest.TestCase):
    def test_exact_scope_and_restore(self):
        original=(runtime.FILTERS,runtime.MODULES,runtime.cmp.EXPECTED,runtime.inventory)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"list"
            p.write_text("Valid test names:\n    device8\n    dinput\n    force_feedback\n    hid\n    hotplug\n    joystick8\n")
            with focus.scoped():
                self.assertEqual(runtime.FILTERS,list(focus.FILTERS))
                self.assertEqual(runtime.MODULES,{"dinput","win32u","user32"})
                self.assertEqual(focus.FILTERS,("dinput:device8","dinput:dinput",
                    "dinput:force_feedback","dinput:joystick8","win32u:d3dkmt","user32:input"))
                self.assertEqual(runtime.cmp.EXPECTED,frozenset(focus.FILTERS))
                self.assertEqual(len(runtime.inventory(p,"dinput")),6)
                p.write_text("Valid test names:\n    device8\n    dinput\n    force_feedback\n")
                with self.assertRaises(ValueError):runtime.inventory(p,"dinput")
                p.write_text("Valid test names:\n    input\n    msg\n    unrelated\n")
                self.assertEqual(runtime.inventory(p,"user32"),["input","msg","unrelated"])
                p.write_text("Valid test names:\n    input\n")
                with self.assertRaises(ValueError):runtime.inventory(p,"user32")
            self.assertEqual((runtime.FILTERS,runtime.MODULES,runtime.cmp.EXPECTED,runtime.inventory),original)
            with self.assertRaises(ValueError):
                with focus.scoped(("user32:msg",)):pass
            with self.assertRaisesRegex(RuntimeError,"restore"):
                with focus.scoped(("win32u:d3dkmt",)):raise RuntimeError("restore")
            self.assertEqual((runtime.FILTERS,runtime.MODULES,runtime.cmp.EXPECTED,runtime.inventory),original)
    def test_trace_only_observed_abnormal(self):
        rows={k:{"abnormal_events":{}} for k in focus.FILTERS}
        self.assertEqual(focus.trace_request(rows),[])
        rows["dinput:force_feedback"]["abnormal_events"]["status -1073741819"]="actual fixture event"
        self.assertEqual(focus.trace_request(rows),[("dinput:force_feedback","err-all,fixme-all,+seh")])
        rows["win32u:d3dkmt"]["abnormal_events"]["timeout"]="actual fixture event"
        self.assertEqual(len(focus.trace_request(rows)),2)
        rows["dinput:force_feedback"]["abnormal_events"]={"status -1":"other status"}
        self.assertEqual(focus.trace_request(rows),[("win32u:d3dkmt","err-all,fixme-all,+d3dkmt")])
        rows["dinput:joystick8"]["abnormal_events"]={"timeout":"actual timeout"}
        rows["user32:input"]["abnormal_events"]={"output overflow":"large report","status 255":"large report"}
        self.assertEqual(focus.trace_request(rows),[("dinput:joystick8","err-all,fixme-all,+dinput"),
            ("win32u:d3dkmt","err-all,fixme-all,+d3dkmt")])
        rows["dinput:joystick8"]["abnormal_events"]={"status -1073741819":"actual crash"}
        self.assertEqual(focus.trace_request(rows)[0],("dinput:joystick8","err-all,fixme-all,+seh"))
        rows["user32:input"]["abnormal_events"]={"timeout":"actual timeout","status -1073741819":"actual crash"}
        self.assertEqual(len(focus.trace_request(rows)),2)
        rows["dinput:joystick8"]["abnormal_events"]["timeout"]="contradictory"
        with self.assertRaisesRegex(ValueError,"contradictory"):focus.trace_request(rows)
    def test_exact_base_pin(self):
        p=json.loads((focus.HERE/"product77-pins.json").read_text())
        q=json.loads((focus.HERE/"product78-pins.json").read_text())
        focus.base77.validate_pins(p);focus.replay.product.validate_pins(q)
        self.assertEqual(p["head"],q["base"])
        for key in ("head","merge","merge_tree","patch_tree","series_sha256","run_id"):
            bad=copy.deepcopy(p);bad[key]="wrong"
            with self.assertRaises(ValueError):focus.base77.validate_pins(bad)
if __name__=="__main__":unittest.main(verbosity=2)
