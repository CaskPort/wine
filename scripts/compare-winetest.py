#!/usr/bin/env python3
"""Compare Wine winetest -J reports; provenance is an external prerequisite."""
import argparse
import json
import re
import sys
from collections import Counter
import xml.etree.ElementTree as ET
from pathlib import Path

EXPECTED = frozenset(
    ["user32:input", "user32:msg", "xinput1_3:xinput",
     "win32u:d3dkmt", "win32u:win32u"]
    + ["dinput:" + x for x in ("device8", "dinput", "force_feedback", "hid",
                             "hotplug", "joystick8")]
)
MAX_XML = 32 * 1024 * 1024


def number(node, key):
    value = node.get(key, "")
    if not re.fullmatch(r"[0-9]{1,10}", value):
        raise ValueError(f"invalid {key}: {value!r}")
    return int(value)


def signature(key, name, message):
    # report_test_done formats name = module:subtest source:line message.
    # Ignore only source line numbers; retain exact source and complete
    # assertion output. Changed runtime values conservatively stay new.
    m = re.fullmatch(re.escape(key) + r" ([^:\n]+):[0-9]+ (.*)", name, re.S)
    if not m or m.group(2) != message:
        raise ValueError(f"{key}: malformed assertion identity")
    return m.group(1) + " " + message


def parse(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_XML + 1)
    if len(raw) > MAX_XML:
        raise ValueError("XML too large")
    source = raw.decode("utf-8")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)\b", source, re.I):
        raise ValueError("DTD/entity declarations forbidden")
    root = ET.fromstring(source)
    if root.tag != "testsuites" or any(x.tag != "testsuite" for x in root):
        raise ValueError("not winetest testsuites")
    out = {}
    for suite in root:
        key = suite.get("name")
        if key not in EXPECTED or key in out:
            raise ValueError(f"unexpected/duplicate suite: {key!r}")
        tests, failures, skips = (number(suite, k) for k in ("tests", "failures", "skipped"))
        if failures > tests:
            raise ValueError(f"{key}: impossible failure count")
        ordinary, todo, skip_lines, success, abnormal, signatures = [], [], [], [], [], []
        for case in suite:
            if case.tag != "testcase" or case.get("classname") != key:
                raise ValueError(f"{key}: inconsistent testcase")
            name = case.get("name", "")
            n = number(case, "assertions")
            children = [x.tag for x in case]
            if any(tag not in {"system-out", "failure", "skipped"} for tag in children):
                raise ValueError(f"{key}: unknown testcase outcome")
            message = case.findtext("system-out", "")
            if children == [] and re.fullmatch(r"[0-9]+ succeeding tests", name):
                if int(name.split()[0]) != n or n == 0:
                    raise ValueError(f"{key}: malformed aggregate success")
                success.append(n)
            elif children == ["system-out", "skipped"] and name.startswith(key + " ") and n == 1:
                if not message.startswith("Tests skipped: "):
                    raise ValueError(f"{key}: malformed skip")
                skip_lines.append(name)
            elif children == ["system-out", "failure"] and name.startswith(key + " "):
                if re.fullmatch(re.escape(key) + r" (timeout|status -?[0-9]+|output overflow)", name):
                    abnormal.append(name)
                elif n != 1:
                    raise ValueError(f"{key}: non-assertion failure")
                elif message.startswith("Test failed: "):
                    ordinary.append(name)
                    signatures.append(signature(key, name, message))
                elif message.startswith(("Test succeeded inside todo block: ",
                                         "Test succeeded inside flaky todo block: ")):
                    todo.append(name)
                    signatures.append(signature(key, name, message))
                else:
                    raise ValueError(f"{key}: unknown failure kind")
            else:
                raise ValueError(f"{key}: malformed testcase")
        if len(success) > 1:
            raise ValueError(f"{key}: duplicate success aggregate")
        reasons = []
        if not tests:
            reasons.append("zero assertions")
        if skips or skip_lines:
            reasons.append(f"skipped assertions: declared={skips}, reported={len(skip_lines)}")
        if abnormal:
            reasons.extend(abnormal)
        if len(ordinary) + len(todo) != failures:
            reasons.append("failure count disagrees with emitted assertions")
        # Wine counts skips outside tests but subtracts skips from its success
        # aggregate. Compare arithmetic only on zero-skip suites.
        if not skips and not skip_lines and sum(success) + failures != tests:
            reasons.append("assertion count mismatch")
        out[key] = {"tests": tests, "failures": failures, "skipped": skips,
                    "ordinary_failures": ordinary, "unexpected_todo_passes": todo,
                    "failure_signatures": signatures, "incomplete": reasons}
    for key in sorted(EXPECTED - out.keys()):
        out[key] = {"incomplete": ["missing suite"]}
    return out


def compare(baseline, candidate, ge=None):
    lanes = {"baseline": baseline, "candidate": candidate}
    if ge is not None:
        lanes["ge"] = ge
    incomplete = {label: {k: v["incomplete"] for k, v in lane.items()
                          if v["incomplete"]} for label, lane in lanes.items()}
    # Loss of assertions can hide a regression without an explicit skip.
    # Keep the comparison incomplete until equivalent coverage is established.
    for key in sorted(EXPECTED):
        a = baseline[key]
        for label in ("candidate", "ge") if ge is not None else ("candidate",):
            b = lanes[label][key]
            if not a["incomplete"] and not b["incomplete"] and b["tests"] < a["tests"]:
                incomplete[label].setdefault(key, []).append(
                    f"assertion coverage decreased: baseline={a['tests']}, {label}={b['tests']}")
    # GE is advisory: never suppress a candidate failure on a GE result and
    # never turn an incomplete GE suite into a successful comparison.
    if incomplete["baseline"] or incomplete["candidate"]:
        status = "incomplete"
    else:
        status = "no_new_failure_functions"
    new, recovered, changed, ge_only, unmatched = [], [], {}, [], {}
    for key in sorted(EXPECTED):
        a, b = baseline[key], candidate[key]
        if a["incomplete"] or b["incomplete"]:
            continue
        added = Counter(b["failure_signatures"]) - Counter(a["failure_signatures"])
        if added or b["failures"] > a["failures"]:
            new.append(key)
            unmatched[key] = dict(sorted(added.items()))
        if a["failures"] and not b["failures"]:
            recovered.append(key)
        if a["failures"] != b["failures"] or a["tests"] != b["tests"]:
            changed[key] = {label: {n: v[n] for n in ("tests", "failures")}
                            for label, v in (("baseline", a), ("candidate", b))}
        if ge is not None and b["failures"] and key not in incomplete["ge"] and not ge[key]["failures"]:
            ge_only.append(key)
    if new and status != "incomplete":
        status = "new_failure_functions"
    return {"comparison_only": True, "provenance_verified": False,
            "status": status, "new_failure_functions": new,
            "unexpected_pass_functions": recovered, "new_failure_signatures": unmatched,
            "unexpected_todo_passes": {
                label: {k: v["unexpected_todo_passes"] for k, v in lane.items()
                        if v.get("unexpected_todo_passes")} for label, lane in lanes.items()},
            "assertion_count_changes": changed,
            "stack_fails_ge_passes": ge_only if ge is not None else None,
            "incomplete": incomplete, "lanes": lanes}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline", required=True)
    p.add_argument("--candidate", required=True)
    p.add_argument("--ge")
    args = p.parse_args()
    try:
        result = compare(parse(args.baseline), parse(args.candidate),
                         parse(args.ge) if args.ge else None)
    except (OSError, ValueError, ET.ParseError) as exc:
        print(json.dumps({"comparison_only": True, "provenance_verified": False,
                          "status": "invalid_report", "error": str(exc)}))
        return 2
    print(json.dumps(result, sort_keys=True, indent=2))
    return {"no_new_failure_functions": 0, "new_failure_functions": 1,
            "incomplete": 2}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
