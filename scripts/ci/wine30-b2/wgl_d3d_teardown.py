#!/usr/bin/env python3
"""Archive-only targeted API probe; compile only standalone PE binaries."""
import argparse,json,os,re,shutil,sys
from pathlib import Path
import focus,partial,runtime,bundle

MODES=("gl-only","d3d9-only","mixed9","mixedall")
ROUNDS=8
req=partial.req

class ProbeFinished(Exception):
    pass

def expected(mode):
    phases=["create_window_begin","create_window_end"]
    if mode!="d3d9-only": phases+=["wgl_setup_begin","wgl_setup_end"]
    if mode!="gl-only":
        phases += [f"d3d9_{kind}_{point}" for kind in ("export","import") for point in ("begin","end")]
    if mode=="mixedall":
        phases += [f"{kind}_{point}" for kind in
            ("dxgi","d3d10","d3d11","d3d11_release","d3d10_release","dxgi_release") for point in ("begin","end")]
    if mode!="gl-only":
        phases += [f"d3d9_{kind}_release_{point}" for kind in ("import","export") for point in ("begin","end")]
    if mode!="d3d9-only":
        phases += [f"{kind}_{point}" for kind in
            ("make_current_null","delete_context","release_dc") for point in ("begin","end")]
    return phases+["destroy_window_begin","destroy_window_end","cycle_done"]

def parse(path,mode,rc,error):
    text=path.read_text(errors="replace")
    marker=re.compile(r"(?m)^WGLD3D ([a-z0-9-]+) (\d+) ([^\n]+)$")
    observed=[(m.group(1),int(m.group(2)),m.group(3)) for m in marker.finditer(text)]
    wanted=[(mode,i,s) for i in range(ROUNDS) for s in expected(mode)]+[(mode,ROUNDS,"all_done")]
    req(observed,"no actual PE operation markers")
    failure=[x for x in observed if x[2].startswith("failure:")]
    regular=[x for x in observed if not x[2].startswith("failure:")]
    req(regular==wanted[:len(regular)],"unexpected operation order or duplicate marker")
    req(len(failure)<=1 and (not failure or observed[-1]==failure[0]),"invalid failure marker")
    req(not failure or (len(regular)<len(wanted) and failure[0][:2]==wanted[len(regular)][:2]),
        "wrong failure iteration")
    if rc==0:
        req(not error and not failure and regular==wanted,"false-success or incomplete process")
        result="completed"
    elif rc==1:
        req(not error and len(failure)==1 and bool(regular),"missing API failure marker")
        result="api_failure"
    elif rc is None:
        req(error and not failure and regular!=wanted,"invalid timeout/log-overflow witness")
        result="bounded_stop"
    else: raise ValueError("unexpected PE result")
    return dict(mode=mode,status=result,exit=rc,error=error,last_marker=regular[-1],
                next_expected=wanted[len(regular)] if len(regular)<len(wanted) else None,
                cycles_done=sum(x[2]=="cycle_done" for x in regular),api_failure=failure)

def lane(install,oracle,exe,work,report,bits):
    runtime.pe(exe,bits)
    arch="i386" if bits==32 else "x86_64"
    original=runtime.run
    rows=[]
    def intercept(*args,**kwargs):
        if args[2].name!="winetest-console.log":
            return original(*args,**kwargs)
        req(args[0][-1]=="win32u:d3dkmt","wrong final invocation")
        for mode in MODES:
            logfile=report/(mode+".log")
            rc=None;error=None
            try:
                rc=original([args[0][0],str(exe),mode],args[1],logfile,90,
                            allowed=(0,1),owned_groups=kwargs["owned_groups"])
            except ValueError as exc:
                error=str(exc)
                if error != "timeout or log overflow: "+logfile.name: raise
            row=parse(logfile,mode,rc,error)
            row["log_sha"]=runtime.sha(logfile)
            rows.append(row)
            if rc is None:
                # No additional processes are launched into an uncertain server.
                break
        raise ProbeFinished()
    with focus.scoped(("win32u:d3dkmt",)):
        runtime.run=intercept
        try:
            try:
                runtime.lane(install,oracle/f"winetest-{arch}.exe",oracle/f"boot-{bits}.exe",work,report,bits)
            except ProbeFinished:
                pass
            else: raise ValueError("standalone probe interception not exercised")
        finally: runtime.run=original
        partial.evidence_controls(report)
        embedded=work/"extracted/win32u_test.exe"
        runtime.pe(embedded,bits)
        module_inventory=runtime.inventory(report/"win32u-list.log","win32u")
        req(rows and [x["mode"] for x in rows]==list(MODES[:len(rows)]),"bad mode inventory")
        result=dict(bits=bits,rows=rows,unattempted=list(MODES[len(rows):]),
             binary_sha=runtime.sha(exe),boot_sha=runtime.sha(oracle/f"boot-{bits}.exe"),
             oracle_sha=runtime.sha(oracle/f"winetest-{arch}.exe"),embedded_sha=runtime.sha(embedded),
             embedded_inventory=module_inventory,full_b2=False,official_baseline=False)
        (report/"probe.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    shutil.rmtree(work)
    return result

def run(work,out):
    req((work/"focus-seal.json").is_file() and not any(k in os.environ for k in
          ("GH_TOKEN","GITHUB_TOKEN","ACTIONS_ID_TOKEN_REQUEST_TOKEN")),"sealed credential-free probe required")
    stock=work/"stock-package/stock";oracle=stock/"oracle"
    evidence=json.loads((work/"oracle-evidence.json").read_text())
    installs={"base77":work/"base77/install","head78":work/"candidate/install"}
    manifests={k:json.loads((p.parent/"candidate-install-tree.json").read_text()) for k,p in installs.items()}
    binaries={b:work/f"probe-{b}.exe" for b in (32,64)}
    binary_hashes={b:runtime.sha(p) for b,p in binaries.items()}
    def trees():
        req(focus.stock_evidence(stock)==evidence and all(bundle.tree_manifest(installs[k])==v for k,v in manifests.items())
            and all(runtime.sha(binaries[b])==h for b,h in binary_hashes.items()),"sealed identity drift")
    trees()
    out.mkdir(mode=0o700)
    pair=partial.capture_pair_environment(out/"environment.json",out/"host-architecture.json")
    def check(tag):
        partial.same_pair_environment(pair,partial.capture_pair_environment(out/(tag+"-environment.json"),out/(tag+"-host.json")))
        trees()
    result={}
    for bits in (32,64):
        rows={}
        for side in installs:
            tag=f"{side}-pe{bits}"
            check(tag+"-before")
            rows[side]=lane(installs[side],oracle,binaries[bits],work/tag,out/tag,bits)
            check(tag+"-after")
        for key in ("binary_sha","boot_sha","oracle_sha","embedded_sha","embedded_inventory"):
            req(rows["base77"][key]==rows["head78"][key],"paired identity mismatch "+key)
        result[str(bits)]=rows
    (out/"probe-summary.json").write_text(json.dumps(dict(results=result,full_b2=False,
      official_baseline=False,comparison_not_used=True),sort_keys=True,indent=2)+"\n")
    return 2

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("seal","run"))
    p.add_argument("work",type=Path);p.add_argument("out",type=Path,nargs="?");a=p.parse_args()
    req(os.environ.get("GITHUB_REF")==focus.BRANCH and os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted","hosted branch only")
    if a.mode=="seal": focus.seal(a.work)
    else: sys.exit(run(a.work,a.out))
