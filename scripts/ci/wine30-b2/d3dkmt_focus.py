#!/usr/bin/env python3
"""One-suite assertion/GL/COM teardown trace; never a B2 comparison."""
import argparse
import json
import os
import re
import shutil
import sys
from pathlib import Path

import focus
import partial
import runtime
import bundle

SUITE = "win32u:d3dkmt"
DEBUG = "err-all,fixme-all,+d3dkmt,+wgl,+opengl,+d3d9,+d3d11,+dxgi"
req = partial.req
# Exact source blob df9540885f1296e827e9d1c2850b41d5233352a0.
LINES = {5196: "last historically visible D3D11 texture3D assertion",
         5865: "D3D12 export release", 5866: "D3D11 import release",
         5867: "D3D11 export release", 5868: "D3D10 import release",
         5869: "D3D10 export release", 5870: "DXGI factory release",
         5871: "D3D9 import release", 5872: "D3D9 export release",
         4202: "wglMakeCurrent(NULL) returned", 4204: "wglDeleteContext returned",
         4206: "ReleaseDC returned", 6479: "next shared-fences window creation returned",
         6486: "next shared-fences Vulkan-device creation returned"}


def landmarks(raw, console):
    # Preserve each raw assertion (including ordinary failures and todo).
    # 4202–4206 are reusable helper lines; only after the last resource-loop
    # assertion can they localize that cleanup, and repeats stay distinct.
    text = raw.read_text(errors="strict")
    starts = re.findall(r"(?m)^win32u:d3dkmt start ([^\n]+)$", text)
    done = re.findall(r"(?m)^win32u:d3dkmt:([0-9a-f]+) done \((-?\d+)\) in (\d+)s (\d+)B$", text)
    req(starts == ["dlls/win32u/tests/d3dkmt.c"] and len(done) == 1,
        "missing or ambiguous exact suite boundary")
    lines = [(int(m.group(1)), m.group(0)) for m in re.finditer(
        r"(?m)^d3dkmt\.c:(\d+):[0-9.]+ [^\n]*$", text)]
    req(len(lines) > 0, "no source assertions")
    req(any(5864 < n < 5873 and "Test succeeded" in s for n,s in lines) or
        sum("Test succeeded" in s for _,s in lines) >= 30,
        "success-report instrumentation not observed")
    pivot = max((i for i,(n,_) in enumerate(lines) if n == 5196), default=-1)
    req(pivot >= 0, "historical resource-loop anchor not reached")
    tail = lines[pivot:]
    marks = [{"line":n,"name":LINES[n],"raw":s} for n,s in tail if n in LINES]
    req(marks and marks[0]["line"]==5196,"missing teardown anchor")
    pid,status,seconds,bytes_ = done[0]
    # No causal classification from last logging event; actual trace retained.
    return dict(suite=SUITE,pid=pid,raw_status=int(status),raw_elapsed_s=int(seconds),
                raw_output_bytes=int(bytes_),assertion_count=len(lines),
                source_landmarks=marks,last_source_assertions=tail[-15:],
                console_tail=console.read_text(errors="replace").splitlines()[-40:],
                trace_only=True,official_baseline=False,comparison_not_used=True)


def trace_lane(install,oracle,work,report,bits):
    arch = "i386" if bits == 32 else "x86_64"
    original = runtime.run
    exits = []
    strict_error = None

    def instrumented(*args,**kwargs):
        if args[2].name != "winetest-console.log":
            return original(*args,**kwargs)
        a = list(args)
        req("-e" in a[0] and "-w" in a[0] and a[0][a[0].index("-w")+1]=="120"
            and a[0][-1]==SUITE,"oracle invocation drift")
        a[1] = dict(a[1], WINEDEBUG=DEBUG, WINETEST_REPORT_SUCCESS="1")
        code = original(*a,**kwargs)
        exits.append(code)
        return code

    with focus.scoped((SUITE,)):
        runtime.run = instrumented
        try:
            try:
                runtime.lane(install,oracle/f"winetest-{arch}.exe",oracle/f"boot-{bits}.exe",work,report,bits)
            except ValueError as exc:
                strict_error = str(exc)
                if strict_error != SUITE+": incomplete XML":
                    raise
        finally:
            runtime.run = original
        partial.evidence_controls(report)
        req(len(exits)==1,"missing actual winetest exit")
        exe = work/"extracted/win32u_test.exe"
        runtime.pe(exe,bits)
        inventory = runtime.inventory(report/"win32u-list.log","win32u")
        row = landmarks(report/"winetest.log",report/"winetest-console.log")
        req((row["raw_status"] == 258) == (strict_error is not None),
            "timeout vs incomplete XML disagreement")
        row.update(bits=bits,debug=DEBUG,success_reporting=True,strict_error=strict_error,
            actual_winetest_exit=exits[0],oracle_sha=runtime.sha(oracle/f"winetest-{arch}.exe"),
            embedded_module_sha=runtime.sha(exe),embedded_inventory=inventory,
            boot_sha=runtime.sha(oracle/f"boot-{bits}.exe"),
            raw_sha=runtime.sha(report/"winetest.log"),xml_sha=runtime.sha(report/"winetest.xml"),
            console_sha=runtime.sha(report/"winetest-console.log"))
        (report/"d3dkmt-trace.json").write_text(json.dumps(row,indent=2,sort_keys=True)+"\n")
    shutil.rmtree(work)
    return row


def run(work,out):
    req((work/"focus-seal.json").is_file() and not any(k in os.environ for k in
        ("GH_TOKEN","GITHUB_TOKEN","ACTIONS_ID_TOKEN_REQUEST_TOKEN")),"sealed credential-free trace required")
    stock=work/"stock-package/stock";oracle=stock/"oracle"
    evidence=json.loads((work/"oracle-evidence.json").read_text())
    base,head=work/"base77",work/"candidate"
    installs={"base77":base/"install","head78":head/"install"}
    manifests={"base77":json.loads((base/"candidate-install-tree.json").read_text()),
               "head78":json.loads((head/"candidate-install-tree.json").read_text())}
    def trees():
        req(focus.stock_evidence(stock)==evidence and all(bundle.tree_manifest(installs[k])==v
            for k,v in manifests.items()),"sealed runtime or oracle identity drift")
    trees()
    out.mkdir(mode=0o700)
    pair=partial.capture_pair_environment(out/"environment.json",out/"host-architecture.json")
    def check(tag):
        current=partial.capture_pair_environment(out/(tag+"-environment.json"),out/(tag+"-host.json"))
        partial.same_pair_environment(pair,current)
        trees()
    results={}
    for bits in (32,64):
        rows={}
        for side in ("base77","head78"):
            tag=f"{side}-pe{bits}"
            check(tag+"-before")
            rows[side]=trace_lane(installs[side],oracle,work/tag,out/tag,bits)
            check(tag+"-after")
        for key in ("bits","oracle_sha","embedded_module_sha","embedded_inventory","boot_sha"):
            req(rows["base77"][key]==rows["head78"][key],"paired oracle drift: "+key)
        results[str(bits)]=rows
    (out/"trace-summary.json").write_text(json.dumps(dict(results=results,trace_only=True,
       official_baseline=False,comparison_not_used=True,full_b2=False),indent=2,sort_keys=True)+"\n")
    return 2


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("seal","run"));p.add_argument("work",type=Path)
    p.add_argument("out",type=Path,nargs="?");a=p.parse_args()
    req(os.environ.get("GITHUB_REF")==focus.BRANCH and
        os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted","focus hosted branch only")
    if a.mode=="seal":
        focus.seal(a.work)
    else:
        sys.exit(run(a.work,a.out))
