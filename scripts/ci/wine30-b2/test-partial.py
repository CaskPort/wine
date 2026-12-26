#!/usr/bin/env python3
"""Synthetic diagnostic parser negatives; never actual baseline reports."""
import copy,json,tempfile,unittest,xml.etree.ElementTree as ET
from pathlib import Path
import partial as p

def fixture(root):
    x=ET.Element("testsuites"); raw=[]
    for key in sorted(p.cmp.EXPECTED):
        source=key.split(":")[1]+".c"
        skipped=int(key=="dinput:device8")
        suite=ET.SubElement(x,"testsuite",name=key,tests="4",failures="0",skipped=str(skipped))
        if skipped:
            cid=ET.SubElement(suite,"testcase",classname=key,name=f"{key} {source}:9 Tests skipped: fixture absent",assertions="1")
            ET.SubElement(cid,"system-out").text="Tests skipped: fixture absent";ET.SubElement(cid,"skipped")
        ET.SubElement(suite,"testcase",classname=key,name=f"{4-skipped} succeeding tests",assertions=str(4-skipped))
        raw.extend([key+" start "+source,f"01ab:{key}:0 4 tests executed (0 marked as todo, 0 as flaky, 0 failures), {skipped} skipped.",key+":01ab done (0)"])
    xml=root/"xml";text=root/"raw";ET.ElementTree(x).write(xml,encoding="utf-8");text.write_text("\n".join(raw)+"\n")
    return text,xml
class Cases(unittest.TestCase):
    def test_partial_rejects_unsafe_mutations(self):
        with tempfile.TemporaryDirectory() as t:
            r=Path(t);raw,xml=fixture(r)
            result=p.observation(raw,xml,0)
            self.assertEqual(result["dinput:device8"]["skipped"],1)
            self.assertEqual(len(result),11)
            self.assertEqual(len(result["dinput:device8"]["skip_rows"]),1)
            original=raw.read_text()
            for bad in (original.replace("dinput:device8 start","no:device8 start"),original.replace("1 skipped.","2 skipped."),original.replace("dinput:device8:01ab done (0)","dinput:device8:01ab done (1)"),original+"dinput:device8 start x.c\n",original.replace("1 skipped.\n","1 skipped.\nSilenced 0 todos, 1 skips and 0 traces.\n")):
                raw.write_text(bad)
                with self.assertRaises(ValueError):p.observation(raw,xml,0)
            raw.write_text(original)
            with self.assertRaises(ValueError):p.observation(raw,xml,3)
            x=ET.parse(xml);x.getroot()[0].set("skipped","2");x.write(xml)
            with self.assertRaises(ValueError):p.observation(raw,xml,0)
    def test_compare_always_partial_and_new_signature_visible(self):
        with tempfile.TemporaryDirectory() as t:
            raw,x=fixture(Path(t));rows=p.observation(raw,x,0)
            a=dict(bits=32,modules={"dinput":{}},filters=["fixed"],oracle_sha="a",boot_sha="b",rows=rows)
            b=copy.deepcopy(a)
            b["rows"]["dinput:device8"]["failure_signatures"]=["observed additional failure"]
            b["rows"]["dinput:device8"]["failures"]=1
            report=p.compare(a,b)
            self.assertEqual(report["status"],"incomplete_diagnostic_only")
            self.assertFalse(report["official_baseline"])
            self.assertFalse(report["attested"])
            self.assertEqual(report["observed_by_suite"]["dinput:device8"]["observed_new_failure_signatures"],{"observed additional failure":1})
            b["oracle_sha"]="wrong"
            with self.assertRaises(ValueError):p.compare(a,b)
    def test_producer_drift_label_and_pair_cannot_drift(self):
        env=dict(dependencies=["liba:amd64\t1","libb:amd64\t3"],image_os="ubuntu24",
                 image_version="old",policy=p.bundle.policy_hashes(),runner="github-hosted")
        current=copy.deepcopy(env)
        self.assertTrue(p.producer_environment_delta(env,current)["producer_environment_matches"])
        current.update(dependencies=["liba:amd64\t2","libc:amd64\t4"],image_version="new")
        delta=p.producer_environment_delta(env,current)
        self.assertFalse(delta["producer_environment_matches"])
        self.assertFalse(delta["original_baseline_match_claimed"])
        self.assertEqual(delta["dependency_changes"],{"liba:amd64":{"producer":"1","paired_host":"2"},
              "libb:amd64":{"producer":"3","paired_host":None},"libc:amd64":{"producer":None,"paired_host":"4"}})
        host=dict(machine="x86_64",dpkg_architecture="amd64",kernel="same")
        pair=dict(environment=current,host=host)
        p.same_pair_environment(pair,copy.deepcopy(pair))
        for change in ("policy","dependencies","image_version","runner","image_os","host"):
            bad=copy.deepcopy(pair)
            if change=="host":bad["host"]["kernel"]="changed"
            else:bad["environment"][change]="changed"
            with self.assertRaises(ValueError):p.same_pair_environment(pair,bad)
        for key,value in (("policy",{}),("runner","self-hosted"),("image_os","ubuntu26"),
                          ("dependencies",["liba:amd64\t1","liba:amd64\t2"])):
            bad=copy.deepcopy(current);bad[key]=value
            with self.assertRaises(ValueError):p.producer_environment_delta(env,bad)

    def test_stock_pins_fail_closed(self):
        source=json.loads((p.HERE/"stock-pins.json").read_text())
        p.pins(source)
        for k in ("head","tree","run","job"):
            bad=copy.deepcopy(source);bad[k]="wrong"
            with self.assertRaises(ValueError):p.pins(bad)
        bad=copy.deepcopy(source);bad["artifacts"]["stock"]["sha256"]="0"*64
        with self.assertRaises(ValueError):p.pins(bad)
if __name__=="__main__":unittest.main(verbosity=2)
