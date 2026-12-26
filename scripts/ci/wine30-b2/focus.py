#!/usr/bin/env python3
"""No-build same-host focused #77 base/#78 head observation; never full B2."""
import argparse,contextlib,importlib.util,json,os,re,shutil,subprocess,sys
from pathlib import Path
import partial,replay,bundle,runtime
import focus_observation
cmp=runtime.cmp
HERE=Path(__file__).resolve().parent
BRANCH="refs/heads/dot/diag-wine77-78-focus"
FILTERS=("dinput:device8","dinput:dinput","dinput:force_feedback","dinput:joystick8",
         "win32u:d3dkmt","user32:input")
TRACE_CASES={
    "dinput:force_feedback": {"status -1073741819":"err-all,fixme-all,+seh"},
    "dinput:joystick8": {"status -1073741819":"err-all,fixme-all,+seh",
                          "timeout":"err-all,fixme-all,+dinput"},
    "win32u:d3dkmt": {"timeout":"err-all,fixme-all,+d3dkmt"},
}
FULL=frozenset(cmp.EXPECTED)
req=partial.req
base77=replay.module("base77","seal-product77.py")

@contextlib.contextmanager
def scoped(filters=FILTERS):
    """Only this subprocess diagnostic uses a reviewed subset. Full embedded
    module inventories stay checked under original wine30-b2 policy."""
    req(bool(filters) and len(filters)==len(set(filters)) and set(filters)<=set(FILTERS),"unreviewed focused filters")
    old=(runtime.FILTERS,runtime.MODULES,cmp.EXPECTED,runtime.inventory,partial.observation)
    def original_full_inventory(path,module):
        saved=cmp.EXPECTED
        try:
            cmp.EXPECTED=FULL
            return old[3](path,module)
        finally:cmp.EXPECTED=saved
    runtime.FILTERS=list(filters);runtime.MODULES={x.split(":")[0] for x in filters}
    cmp.EXPECTED=frozenset(filters);runtime.inventory=original_full_inventory
    partial.observation=focus_observation.observation
    try:yield
    finally:runtime.FILTERS,runtime.MODULES,cmp.EXPECTED,runtime.inventory,partial.observation=old

def stock_evidence(stock):
    # The sealed stock install was verified before removal. Stock runtime is
    # never executed here; keep authentic original oracles and provenance.
    return {str(p.relative_to(stock)):runtime.sha(p) for d in ("metadata","oracle")
            for p in sorted((stock/d).iterdir()) if p.is_file() and not p.is_symlink()}

def seal(work):
    partial.seal(work)
    stock=work/"stock-package/stock"
    install,oracle,env,rows,evidence=partial.verify_stock(stock)
    req(stock_evidence(stock)==evidence,"stock oracle evidence mismatch")
    (work/"oracle-evidence.json").write_text(json.dumps(evidence,sort_keys=True,indent=2)+"\n")
    # Remove only verified unused staged stock install (not shared oracle or
    # provenance) to free room for the exact second runtime package.
    req(install==stock/"stage/usr" and install.is_dir() and not install.is_symlink(),"unexpected stock staging")
    shutil.rmtree(install)
    p=base77.validate_pins(json.loads((HERE/"product77-pins.json").read_text()))
    q=replay.product.validate_pins(json.loads((HERE/"product78-pins.json").read_text()))
    req(p["head"]==q["base"] and p["merge_tree"]=="2d256ad13a06caa20f0b13046eb2289c9225e742","not exact #78 base")
    dest=work/"base77";dest.mkdir(mode=0o700)
    original=replay.product
    try:
        replay.product=base77
        replay.seal_candidate(p,dest)
    finally:replay.product=original
    (work/"focus-seal.json").write_text(json.dumps(dict(base=p,head=q,stock_oracle_evidence=evidence,
        full_b2=False,official_baseline=False),sort_keys=True,indent=2)+"\n")

def trace_request(rows):
    """Only actual observed failure triggers an extra trace. Not comparison."""
    result=[]
    for suite,traces in TRACE_CASES.items():
        matches=[debug for event,debug in traces.items() if event in rows[suite]["abnormal_events"]]
        req(len(matches)<=1,"contradictory abnormal trace events")
        if matches:result.append((suite,matches[0]))
    return result

def trace_lane(install,oracle,work,report,bits,suite,debug):
    """One bounded isolated extra run. Debug output can affect timing/count.
    Never use these results in the no-debug pair or infer fault causality."""
    req(suite in TRACE_CASES and debug in TRACE_CASES[suite].values(),"wrong trace request")
    arch="i386" if bits==32 else "x86_64"
    original=runtime.run;direct=[];failure=None
    def traced(*args,**kwargs):
        # Only the winetest child gets debug channels, not prefix setup.
        if args[2].name=="winetest-console.log":
            a=list(args);a[1]=dict(a[1],WINEDEBUG=debug)
            rc=original(*a,**kwargs);direct.append(rc);return rc
        return original(*args,**kwargs)
    with scoped((suite,)):
        runtime.run=traced
        try:
            try:runtime.lane(install,oracle/f"winetest-{arch}.exe",oracle/f"boot-{bits}.exe",work,report,bits)
            except (OSError,ValueError,subprocess.SubprocessError) as exc:failure=str(exc)
        finally:runtime.run=original
    # Even if logging overflows or actual trace terminates, require known
    # quiescence and display cleanup before any further run.
    partial.evidence_controls(report)
    row=dict(suite=suite,debug=debug,bits=bits,trace_only=True,
             actual_exit=direct,strict_error=failure,comparison_not_used=True)
    (report/"trace-only.json").write_text(json.dumps(row,sort_keys=True,indent=2)+"\n")
    shutil.rmtree(work)

def run(work,out):
    req((work/"focus-seal.json").is_file() and not any(k in os.environ for k in
        ("GH_TOKEN","GITHUB_TOKEN","ACTIONS_ID_TOKEN_REQUEST_TOKEN")),"sealed credential-free focus required")
    stock=work/"stock-package/stock";oracle=stock/"oracle"
    evidence=json.loads((work/"oracle-evidence.json").read_text())
    req(stock_evidence(stock)==evidence,"stock oracle identity")
    env=json.loads((stock/"metadata/environment.json").read_text())
    base,head=work/"base77",work/"candidate"
    installs={"base77":base/"install","head78":head/"install"}
    manifests={"base77":json.loads((base/"candidate-install-tree.json").read_text()),
               "head78":json.loads((head/"candidate-install-tree.json").read_text())}
    def trees():
        req(stock_evidence(stock)==evidence and all(bundle.tree_manifest(installs[k])==v for k,v in manifests.items()),
            "sealed runtime or oracle identity drift")
    trees()
    out.mkdir(mode=0o700)
    (out/"stock-producer-environment.json").write_text(json.dumps(env,sort_keys=True,indent=2)+"\n")
    pair=partial.capture_pair_environment(out/"environment.json",out/"host-architecture.json")
    d=partial.producer_environment_delta(env,pair["environment"])
    (out/"stock-producer-environment-delta.json").write_text(json.dumps(d,sort_keys=True,indent=2)+"\n")
    def check(tag):
        current=partial.capture_pair_environment(out/(tag+"-environment.json"),out/(tag+"-host.json"))
        partial.same_pair_environment(pair,current)
        trees()
    wanted=[]
    for bits in (32,64):
        with scoped():
            rows={}
            for side in ("base77","head78"):
                tag=f"{side}-pe{bits}"
                check(tag+"-before")
                rows[side]=partial.observed_lane(installs[side],oracle,work/tag,out/tag,bits)
                check(tag+"-after")
            report=partial.compare(rows["base77"],rows["head78"])
            report.update(status="focused_diagnostic_only",full_b2=False,official_baseline=False,
                isolated_source_delta="#78 atop exact #77, not causal proof",focused_filters=list(FILTERS),
                paired_environment_checks="all pre/post snapshots identical",
                stock_producer_environment_matches=d["producer_environment_matches"])
            report["source_child_exit_accounting"]={side:{key:{
                "declared_failures":row["failures"], "emitted_failures":row["emitted_failures"],
                "raw_status":row["raw_status"], "matched_child_recount":row["source_child_exit_accounting"]}
                for key,row in value["rows"].items() if "source_child_exit_accounting" in row}
                for side,value in rows.items()}
            (out/f"focus-pe{bits}.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
            # Trace head only for reproduced abnormalities, separately after
            # both ABI no-debug observations; prior red history is preserved.
            for suite,debug in trace_request(rows["head78"]["rows"]):
                wanted.append((bits,suite,debug))
    for bits,suite,debug in wanted:
        tag=f"head78-pe{bits}-trace-"+suite.replace(":","-")
        check(tag+"-before")
        trace_lane(installs["head78"],oracle,work/tag,out/tag,bits,suite,debug)
        check(tag+"-after")
    return 2  # focused evidence is never a complete B2 green.

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("seal","run"))
    p.add_argument("work",type=Path);p.add_argument("out",type=Path,nargs="?");a=p.parse_args()
    req(os.environ.get("GITHUB_REF")==BRANCH and os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted","focus hosted branch only")
    if a.mode=="seal":seal(a.work)
    else:sys.exit(run(a.work,a.out))
