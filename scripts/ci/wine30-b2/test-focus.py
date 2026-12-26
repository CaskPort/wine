#!/usr/bin/env python3
"""Scope and pin controls; no fake runtime evidence."""
import copy,json,tempfile,unittest,xml.etree.ElementTree as ET
from pathlib import Path
import focus,runtime,partial,focus_observation

class Cases(unittest.TestCase):
    def test_exact_scope_and_restore(self):
        original=(runtime.FILTERS,runtime.MODULES,runtime.cmp.EXPECTED,runtime.inventory,partial.observation)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"list"
            p.write_text("Valid test names:\n    device8\n    dinput\n    force_feedback\n    hid\n    hotplug\n    joystick8\n")
            with focus.scoped():
                self.assertIs(partial.observation,focus_observation.observation)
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
            self.assertEqual((runtime.FILTERS,runtime.MODULES,runtime.cmp.EXPECTED,runtime.inventory,partial.observation),original)
            with self.assertRaises(ValueError):
                with focus.scoped(("user32:msg",)):pass
            with self.assertRaisesRegex(RuntimeError,"restore"):
                with focus.scoped(("win32u:d3dkmt",)):raise RuntimeError("restore")
            self.assertEqual((runtime.FILTERS,runtime.MODULES,runtime.cmp.EXPECTED,runtime.inventory,partial.observation),original)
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
    def test_source_child_recount_only_incomplete(self):
        # Source-shaped synthetic records: child 2 + parent (1 own + 2 re-count),
        # three explicit failure lines/status 3, declared sum 5. Never rewrite totals.
        key="user32:input"
        raw_text="\n".join((
            "user32:input start input.c",
            "input.c:300:0.1 Test failed: child one",
            "input.c:301:0.1 Test failed: child two",
            "0002:input:0.2 4 tests executed (0 marked as todo, 0 as flaky, 2 failures), 0 skipped.",
            "input.c:525:0.3 2 failures in child process",
            "input.c:303:0.4 Test failed: parent one",
            "0001:input:0.5 6 tests executed (0 marked as todo, 0 as flaky, 3 failures), 0 skipped.",
            "user32:input:0001 done (3) in 0s 100B", ""))
        x=ET.Element("testsuites")
        suite=ET.SubElement(x,"testsuite",name=key,file="dlls/user32/tests/input.c",time="0.500000",
                            tests="10",failures="5",skipped="0")
        for line,msg in ((300,"child one"),(301,"child two"),(303,"parent one")):
            reason="Test failed: "+msg
            c=ET.SubElement(suite,"testcase",classname=key,name=f"{key} input.c:{line} {reason}",assertions="1")
            ET.SubElement(c,"system-out").text=reason;ET.SubElement(c,"failure")
        ET.SubElement(suite,"testcase",classname=key,name="5 succeeding tests",assertions="5")
        strict=partial.observation
        with tempfile.TemporaryDirectory() as d:
            path=Path(d);raw=path/"raw";xml=path/"xml";raw.write_text(raw_text)
            ET.ElementTree(x).write(xml,encoding="utf-8")
            with focus.scoped((key,)):
                with self.assertRaises(ValueError):strict(raw,xml,3)
                row=partial.observation(raw,xml,3)[key]
                self.assertEqual((row["tests"],row["failures"],row["emitted_failures"],row["raw_status"]),(10,5,3,3))
                self.assertEqual(row["source_child_exit_accounting"],[dict(child_pid="0002",child_summary_failures=2,
                    parent_wait_line=525,parent_recount=2)])
                self.assertIn("failure count disagrees with emitted assertions",row["incomplete"])
                self.assertIn("source-backed child exit re-count in parent summary",row["incomplete"])
                marker="input.c:525:0.3 2 failures in child process"
                for corrupted in (raw_text.replace(marker,""),raw_text.replace(marker,marker+"\n"+marker),
                    raw_text.replace("input.c:525","input.c:526"),raw_text.replace("input.c:525","other.c:525"),
                    raw_text.replace("2 failures in child process","1 failures in child process"),
                    raw_text.replace("0002:input", "0001:input"),raw_text.replace("input:0001 done","input:0002 done"),
                    raw_text.replace("done (3)","done (2)"),raw_text.replace("2 failures in child process","256 failures in child process"),
                    raw_text.replace(marker,"intervening line\n"+marker),
                    raw_text.replace("Test failed: child one","Test failed: changed evidence"),
                    raw_text.replace("0 skipped.\n"+marker,"1 skipped.\n"+marker)):
                    raw.write_text(corrupted)
                    with self.assertRaises(ValueError):partial.observation(raw,xml,3)
                raw.write_text(raw_text)
                suite.set("file","dlls/other/tests/input.c");ET.ElementTree(x).write(xml,encoding="utf-8")
                with self.assertRaises(ValueError):partial.observation(raw,xml,3)
                suite.set("file","dlls/user32/tests/input.c");ET.ElementTree(x).write(xml,encoding="utf-8")
                raw.write_text(raw_text.replace(key,"dinput:device8"))
                for node in x.iter():
                    for name,value in node.attrib.items():node.set(name,value.replace(key,"dinput:device8"))
                ET.ElementTree(x).write(xml,encoding="utf-8")
            with focus.scoped(("dinput:device8",)):
                with self.assertRaisesRegex(ValueError,"normal suite missing summary"):partial.observation(raw,xml,3)
        self.assertIs(partial.observation,strict)
    def test_exact_base_pin(self):
        p=json.loads((focus.HERE/"product77-pins.json").read_text())
        q=json.loads((focus.HERE/"product78-pins.json").read_text())
        focus.base77.validate_pins(p);focus.replay.product.validate_pins(q)
        self.assertEqual(p["head"],q["base"])
        for key in ("head","merge","merge_tree","patch_tree","series_sha256","run_id"):
            bad=copy.deepcopy(p);bad[key]="wrong"
            with self.assertRaises(ValueError):focus.base77.validate_pins(bad)
if __name__=="__main__":unittest.main(verbosity=2)
