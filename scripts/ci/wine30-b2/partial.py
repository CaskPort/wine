#!/usr/bin/env python3
"""Unsigned B2 diagnostic observation: actual paired stock/candidate, never green."""
import argparse,collections,datetime,hashlib,json,os,re,shutil,stat,subprocess,sys,tarfile,zipfile
from pathlib import Path,PurePosixPath
import xml.etree.ElementTree as ET
from decimal import Decimal
import replay,bundle,runtime
cmp=runtime.cmp
HERE=Path(__file__).resolve().parent
HEAD="ec90e6d7b93be0590bf2c57b8c10f31ad4c56f84"
TREE="7e3dd193c19d8e80e374b346ae02e2f301a54c9c"
RUN=51980739450
JOB=160716367240
REF="dot/diag-wine30-b2-pristine"
BRANCH="refs/heads/dot/diag-wine30-b2-partial"
req=replay.req

def pins(p):
    req(p["repository_id"]==1389904798 and p["workflow_id"]==469327525
        and p["head"]==HEAD and p["tree"]==TREE and p["run"]==RUN and p["job"]==JOB and p["attempt"]==1,
        "wrong stock producer pins")
    req(set(p["artifacts"])=={"stock","incomplete"},"artifact inventory")
    for label,ident,size,name,digest in (
      ("stock",17926603445,678841841,"b2-stock-runtime-","13648208c9360e330bfd4f2f2a3a66a34f605a668103d8f57d25c9b46f9a047a"),
      ("incomplete",17927357234,112729,"b2-pristine-INCOMPLETE-","1236841177a68c58088971166c0146513e1ba77695fece4cc0a654221481e249")):
        a=p["artifacts"][label]
        req(a["id"]==ident and a["bytes"]==size and a["name"]==name+HEAD+"-1" and a["sha256"]==digest,"wrong exact artifact pin")
        expiry=datetime.datetime.fromisoformat(a["expires_at"].replace("Z","+00:00"))
        req(expiry>datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(minutes=15),"artifact expired")
    return p

def metadata(p,run,job,commit,artifacts):
    req(run["id"]==RUN and run["workflow_id"]==p["workflow_id"] and run["head_sha"]==HEAD and
        run["head_branch"]==REF and run["repository"]["id"]==1389904798 and run["head_repository"]["id"]==1389904798 and
        run["event"]=="push" and run["path"]==".github/workflows/b2-pristine.yml" and run["run_attempt"]==1 and
        run["status"]=="completed" and run["conclusion"]=="failure","wrong observed failed producer")
    req(commit["sha"]==HEAD and commit["tree"]["sha"]==TREE,"wrong producer tree")
    req(job["id"]==JOB and job["run_id"]==RUN and job["head_sha"]==HEAD and job["run_attempt"]==1 and
        job["name"]=="Build and test pristine Wine" and job["status"]=="completed" and job["conclusion"]=="failure","wrong producer job")
    for label,result in (("Check immutable pristine checkout","success"),("Build unpatched WOW64","success"),
      ("Seal pristine installed runtime for no-rebuild diagnostics","success"),
      ("Upload pristine runtime recovery package (not a baseline)","success"),
      ("Run pristine JUnit reports","failure"),("Save incomplete evidence (never a baseline)","success")):
        rows=[s for s in job["steps"] if s["name"]==label]
        req(len(rows)==1 and rows[0]["status"]=="completed" and rows[0]["conclusion"]==result,"wrong producer step "+label)
    for kind,a in p["artifacts"].items():
        m=artifacts[kind]; w=m["workflow_run"]
        req(m["id"]==a["id"] and m["name"]==a["name"] and m["size_in_bytes"]==a["bytes"] and
            m["digest"]=="sha256:"+a["sha256"] and m["expired"] is False and m["expires_at"]==a["expires_at"] and
            w["id"]==RUN and w["head_sha"]==HEAD and w["head_branch"]==REF and
            w["repository_id"]==w["head_repository_id"]==1389904798,"wrong artifact metadata "+kind)

def zip_seal(archive,row):
    req(archive.stat().st_size==row["bytes"] and runtime.sha(archive)==row["sha256"],"outer ZIP identity")

def extract_stock(archive,out):
    out.mkdir(mode=0o700)
    tar=out/"stock-runtime.tar.gz"
    with zipfile.ZipFile(archive) as z:
        m=replay.product.members(z,{"stock-runtime.tar.gz":800_000_000,"SHA256SUMS":128})
        line=z.read("SHA256SUMS").decode()
        req(re.fullmatch(r"[0-9a-f]{64}  stock-runtime.tar.gz\n",line),"stock inner checksum record")
        with z.open(m["stock-runtime.tar.gz"]) as f,tar.open("xb") as dest:shutil.copyfileobj(f,dest)
        req(tar.stat().st_size==m["stock-runtime.tar.gz"].file_size and runtime.sha(tar)==line.split()[0],"stock inner bytes")
    target=out/"stock";target.mkdir(mode=0o700)
    with tarfile.open(tar,"r:gz") as t:
        names=set();total=0
        for m in t:
            p=PurePosixPath(m.name)
            req(not p.is_absolute() and ".." not in p.parts and str(p)==m.name and m.name not in names,
                "unsafe stock archive member path")
            req(p.parts[0] in ("stage","metadata","oracle") and
                (p.parts[0]!="stage" or len(p.parts)==1 or p.parts[1]=="usr"),"unexpected stock top-level path")
            req(m.isfile() or m.isdir() or m.issym() or m.islnk(),"special stock archive member")
            if m.issym() or m.islnk():
                req(p.parts[:2]==("stage","usr"),"link outside stock install")
                # tarfile data filter additionally rejects link traversal.
                dest=PurePosixPath(m.linkname)
                req(not dest.is_absolute(),"absolute stock link")
            names.add(m.name);total+=m.size
            req(total<6*1024**3 and len(names)<100000,"stock archive expansion")
        t.extractall(target,filter="data")
    tar.unlink()
    return target,line.split()[0]

def verify_stock(stock):
    meta=stock/"metadata";oracle=stock/"oracle";install=stock/"stage/usr"
    req({p.name for p in stock.iterdir()}=={"metadata","oracle","stage"} and
        {p.name for p in (stock/"stage").iterdir()}=={"usr"} and
        {p.name for p in meta.iterdir()}==bundle.META and {p.name for p in oracle.iterdir()}==bundle.ORACLES and
        all(p.is_file() and not p.is_symlink() for p in (*meta.iterdir(),*oracle.iterdir())),"stock inventory")
    req((meta/"source.txt").read_text().splitlines()==[bundle.SOURCE,bundle.TREE] and
        (meta/"archive-sha256.txt").read_text().strip()==bundle.ARCHIVE_SHA,"wrong pristine source")
    context=json.loads((meta/"producer-context.json").read_text())
    bundle.validate_context(context)
    req(context["GITHUB_SHA"]==HEAD and context["GITHUB_RUN_ID"]==str(RUN),"stock exact producer context")
    env=json.loads((meta/"environment.json").read_text())
    req(env["policy"]==bundle.policy_hashes() and env["runner"]=="github-hosted" and env["image_os"] and env["image_version"]
        and env["dependencies"]==(meta/"dpkg.tsv").read_text().splitlines(),"stock environment or policy")
    rows=json.loads((meta/"install-tree.json").read_text())
    req(bundle.tree_manifest(install)==rows,"stock install entire tree mismatch")
    want="".join(f"{runtime.sha(oracle/name)}  {name}\n" for name in ("winetest-i386.exe","winetest-x86_64.exe"))
    req((meta/"oracle-SHA256SUMS").read_text()==want,"stock oracles")
    for bits,arch in ((32,"i386"),(64,"x86_64")):
        runtime.pe(oracle/f"winetest-{arch}.exe",bits);runtime.pe(oracle/f"boot-{bits}.exe",bits)
    evidence={str(p.relative_to(stock)):runtime.sha(p) for p in (*meta.iterdir(),*oracle.iterdir())}
    return install,oracle,env,rows,evidence

def observation(raw,xml,code):
    rows=cmp.parse(xml)
    root=ET.fromstring(xml.read_text())
    text=raw.read_text()
    starts=list(re.finditer(r"(?m)^([a-z0-9_]+:[a-z0-9_]+) start [^\n]*$",text))
    done=list(re.finditer(r"(?m)^([a-z0-9_]+:[a-z0-9_]+):([0-9a-f]+) done \((-?[0-9]+)\) in ([0-9]+)s ([0-9]+)B$",text))
    req(sorted(m.group(1) for m in starts)==sorted(cmp.EXPECTED) and
        sorted(m.group(1) for m in done)==sorted(cmp.EXPECTED),"missing, extra or duplicate raw suite")
    overflow_seen=[]
    for i,(start,end) in enumerate(zip(starts,done)):
        k=start.group(1);row=rows[k]
        req(end.group(1)==k and start.end()<end.start(),"suite order")
        suite=next(s for s in root if s.attrib["name"]==k)
        body=text[start.end():end.start()]
        tail=text[end.end():starts[i+1].start() if i+1<len(starts) else len(text)]
        pid,status,seconds,size=end.group(2),int(end.group(3)),int(end.group(4)),int(end.group(5))
        req(all(int(x)==0 for x in re.findall(r"Silenced [0-9]+ todos, ([0-9]+) skips and [0-9]+ traces\.",body)),"muted skip")
        counts=re.findall(r" ([0-9]+) tests executed \(([0-9]+) marked as todo, ([0-9]+) as flaky, ([0-9]+) failures?\), ([0-9]+) skipped\.",body)
        total,todo,flaky,fail,skip=[sum(int(x[j]) for x in counts) for j in range(5)]
        req(total==row["tests"] and fail==row["failures"] and skip==row["skipped"] and
            todo+flaky+fail<=total,"raw/XML summary disagreement")
        skips=[];emitted=[];abnormal={}
        for t in suite:
            name=t.attrib["name"]
            if t.find("skipped") is not None:
                skips.append(name);emitted.append(name)
            elif t.find("failure") is not None:
                if re.fullmatch(re.escape(k)+r" (timeout|status -?[0-9]+|output overflow)",name):
                    label=name[len(k)+1:]
                    req(label not in abnormal and cmp.number(t,"assertions")==total and
                        t.get("file")==suite.get("file"),"malformed abnormal testcase")
                    abnormal[label]=t
                else:emitted.append(name)
        # Source report_test_done parses each raw source:line[:time] line
        # into the exact JUnit assertion identity, independently of summary.
        observed=[]
        for line in body.splitlines():
            m=re.fullmatch(r"([^:\n]+):([0-9]+)(?::[0-9.]+)? ((?:Tests skipped: |Test failed: |Test succeeded inside todo block: |Test succeeded inside flaky todo block: ).*)",line)
            if m:observed.append(f"{k} {m[1]}:{m[2]} {m[3]}")
        req(collections.Counter(observed)==collections.Counter(emitted),"raw/XML emitted assertion disagreement")
        # Exact WineHQ winetest report_test_done semantics: timeout=WAIT_TIMEOUT
        # (258), status mismatch compared to emitted failures, output overflow
        # raw marker after done above 32KiB. Source counters can be partial or
        # absent for crash/timeout, so preserve uncounted observed rows as red.
        emitted_fail=len(row["ordinary_failures"])+len(row["unexpected_todo_passes"])
        expected_abnormal={}
        if status==258:
            time=Decimal(suite.attrib["time"])
            req(time>=120 and int(time)==seconds,"invalid timeout timing")
            expected_abnormal["timeout"]=f"Test timeout after {suite.attrib['time']} seconds"
        elif status!=emitted_fail:
            expected_abnormal[f"status {status}"]=f"Test exited with status {status}"
        overflow=list(re.finditer(r"(?m)^"+re.escape(k)+r":"+re.escape(pid)+r" The test prints too much data \(([0-9]+) bytes\)$",tail))
        if overflow:
            req(len(overflow)==1 and int(overflow[0].group(1))==size and size>32768,"malformed output overflow")
            expected_abnormal["output overflow"]=f"Test prints too much data ({size//1024}kB > 32kB)"
            overflow_seen.append(f"{k}:{pid} The test prints too much data ({size} bytes)")
        req(set(abnormal)==set(expected_abnormal),"missing or unexpected abnormal marker")
        for label,t in abnormal.items():
            req(t.findtext("system-out")==expected_abnormal[label],"abnormal XML/raw reason mismatch")
        if not abnormal:
            req(bool(counts) and total>0 and len(skips)==skip and emitted_fail==fail,
                "normal suite missing summary or assertion coverage")
            req(status==min(fail,255),"normal suite raw exit/XML disagreement")
            req(row["incomplete"]==([f"skipped assertions: declared={skip}, reported={len(skips)}"] if skip else []),"normal non-skip incomplete report")
        else:
            req(bool(row["incomplete"]),"abnormal suite must remain incomplete")
            # Accept only source-backed comparator reasons, all retained.
            reasons=[]
            if not total:reasons.append("zero assertions")
            if skip or skips:reasons.append(f"skipped assertions: declared={skip}, reported={len(skips)}")
            reasons.extend(k+" "+label for label in abnormal)
            if emitted_fail!=fail:reasons.append("failure count disagrees with emitted assertions")
            # For zero-skip reports the aggregate excludes (possibly partial)
            # summarized failures; comparator already checks that arithmetic.
            req(row["incomplete"]==reasons,"unexplained incomplete coverage in abnormal suite")
        row.update(skip_rows=skips,todo=todo,flaky=flaky,
                   raw_status=status,raw_done_seconds=seconds,raw_output_bytes=size,
                   raw_summary_count=len(counts),emitted_failures=emitted_fail,
                   abnormal_events=expected_abnormal)
    all_overflow=re.findall(r"(?m)^[a-z0-9_]+:[a-z0-9_]+:[0-9a-f]+ The test prints too much data \([0-9]+ bytes\)$",text)
    req(all_overflow==overflow_seen,"unattributed overflow marker")
    req(code==(3 if any(r["failures"] or r["abnormal_events"] for r in rows.values()) else 0),"actual winetest return mismatch")
    return rows


def evidence_controls(report):
    q=json.loads((report/"quiescence.json").read_text())
    req(isinstance(q,list) and len(q)==4 and all(set(x)=={"tag","kill_exit","wait_exit","lock_unowned","owned_groups_gone"}
        and x["tag"]==tag and type(x["kill_exit"]) is int and x["kill_exit"] in (0,1)
        and type(x["wait_exit"]) is int and x["wait_exit"]==0 and x["lock_unowned"] is True and x["owned_groups_gone"] is True
        for x,tag in zip(q,("preflight-1","preflight-2","test-3","test-4"))),"unproven quiescence")
    req(json.loads((report/"cleanup.json").read_text())=={"known_clean":True},"unknown cleanup")

def observed_lane(install,oracle,work,report,bits):
    arch="i386" if bits==32 else "x86_64"
    exe=oracle/f"winetest-{arch}.exe";boot=oracle/f"boot-{bits}.exe"
    code=[];strict_error=None;original=runtime.run
    def actual(*args,**kwargs):
        rc=original(*args,**kwargs)
        if args[2].name=="winetest-console.log":code.append(rc)
        return rc
    runtime.run=actual
    try:
        try:runtime.lane(install,exe,boot,work,report,bits)
        except ValueError as e:
            strict_error=str(e)
            if not re.fullmatch(r"[a-z0-9_]+:[a-z0-9_]+: incomplete XML",strict_error):raise
    finally:runtime.run=original
    req(len(code)==1,"missing actual direct winetest exit")
    (report/"direct-winetest-exit.json").write_text(json.dumps(
        {"actual_exit":code[0],"strict_error":strict_error},sort_keys=True)+"\n")
    evidence_controls(report)
    for name in ("preflight","test"):
        req((report/(name+"-boot.log")).read_text().splitlines().count(f"wow64-probe-ok:{bits}")==1,"boot receipt")
    rows=observation(report/"winetest.log",report/"winetest.xml",code[0])
    req(bool(strict_error)==any(r["incomplete"] for r in rows.values()),"strict incomplete gate disagrees")
    modules={}
    for m in sorted(runtime.MODULES):
        test=work/"extracted"/(m+"_test.exe");runtime.pe(test,bits)
        modules[m]=dict(names=runtime.inventory(report/(m+"-list.log"),m),sha256=runtime.sha(test))
    receipt=dict(bits=bits,strict_error=strict_error,actual_exit=code[0],modules=modules,
                 filters=runtime.FILTERS,oracle_sha=runtime.sha(exe),boot_sha=runtime.sha(boot),
                 wine_sha=runtime.sha(install/"bin/wine"),server_sha=runtime.sha(install/"bin/wineserver"),
                 raw_sha=runtime.sha(report/"winetest.log"),xml_sha=runtime.sha(report/"winetest.xml"),
                 rows=rows,official_baseline=False)
    (report/"partial-observation.json").write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")
    # Only own disposable work and after four quiescence + cleanup proofs.
    shutil.rmtree(work)
    return receipt

def compare(a,b):
    for key in ("bits","modules","filters","oracle_sha","boot_sha"):
        req(a[key]==b[key],"paired oracle or module mismatch: "+key)
    strict=cmp.compare(a["rows"],b["rows"])
    changes={}
    for k in sorted(cmp.EXPECTED):
        x,y=a["rows"][k],b["rows"][k]
        changes[k]=dict(stock={n:x[n] for n in ("tests","failures","skipped","skip_rows","ordinary_failures","unexpected_todo_passes","todo","flaky","incomplete","raw_status","raw_done_seconds","raw_output_bytes","raw_summary_count","emitted_failures","abnormal_events")},
            candidate={n:y[n] for n in ("tests","failures","skipped","skip_rows","ordinary_failures","unexpected_todo_passes","todo","flaky","incomplete","raw_status","raw_done_seconds","raw_output_bytes","raw_summary_count","emitted_failures","abnormal_events")},
            observed_new_failure_signatures=dict(collections.Counter(y["failure_signatures"])-collections.Counter(x["failure_signatures"])),
            observed_missing_failure_signatures=dict(collections.Counter(x["failure_signatures"])-collections.Counter(y["failure_signatures"])),
            covered_without_skips=not x["incomplete"] and not y["incomplete"] and y["tests"]>=x["tests"])
    return dict(status="incomplete_diagnostic_only",official_baseline=False,attested=False,
                same_host=True,ge="not_run",strict_comparison=strict,observed_by_suite=changes)

def seal(work):
    p=pins(json.loads((HERE/"stock-pins.json").read_text()))
    api=replay.attest.api; repo="repos/CaskPort/wine/"
    work.mkdir(mode=0o700)
    run=api(repo+f"actions/runs/{RUN}");job=api(repo+f"actions/jobs/{JOB}");commit=api(repo+f"git/commits/{HEAD}")
    metas={k:api(repo+f"actions/artifacts/{a['id']}") for k,a in p["artifacts"].items()}
    metadata(p,run,job,commit,metas)
    for kind,a in p["artifacts"].items():
        path=work/(kind+".zip");replay.download(a["id"],path);zip_seal(path,a)
    stock,inner=extract_stock(work/"stock.zip",work/"stock-package")
    (work/"stock.zip").unlink()
    verify_stock(stock)
    # Historical incomplete ZIP is preserved exactly, never converted to a baseline.
    with zipfile.ZipFile(work/"incomplete.zip") as z:
        for bits in (32,64):
            for name in ("winetest.log","winetest.xml","quiescence.json","cleanup.json"):
                req(z.getinfo(f"b2-evidence/pe{bits}/{name}").file_size>0,"historical evidence missing")
    candidate=work/"candidate";candidate.mkdir(mode=0o700)
    q=replay.product.validate_pins(json.loads((HERE/"product78-pins.json").read_text()))
    replay.seal_candidate(q,candidate)
    (work/"seal.json").write_text(json.dumps(dict(stock=p,stock_inner_sha256=inner,candidate=q,official_baseline=False),indent=2)+"\n")

def package_versions(env):
    rows=env["dependencies"]
    req(isinstance(rows,list) and rows==sorted(rows),"invalid dependency inventory order")
    packages={}
    for line in rows:
        req(isinstance(line,str) and line.count("\t")==1,"malformed dependency row")
        name,version=line.split("\t")
        req(bool(re.fullmatch(r"[a-zA-Z0-9+.-]+:[a-zA-Z0-9-]+",name)) and bool(version)
            and name not in packages,"duplicate or malformed dependency identity")
        packages[name]=version
    req(bool(packages),"empty dependency inventory")
    return packages

def producer_environment_delta(producer,replay_env):
    fields={"dependencies","image_os","image_version","policy","runner"}
    req(set(producer)==set(replay_env)==fields,"unexpected environment schema")
    # Only historical producer image VERSION and package version/inventory
    # drift are annotations. Policy, runner class, OS family are not relaxed.
    req(producer["policy"]==replay_env["policy"]==bundle.policy_hashes(),
        "producer/replay policy mismatch")
    req(producer["runner"]==replay_env["runner"]=="github-hosted" and
        producer["image_os"]==replay_env["image_os"]=="ubuntu24" and
        producer["image_version"] and replay_env["image_version"],"producer/replay runner or OS mismatch")
    a,b=package_versions(producer),package_versions(replay_env)
    changes={n:{"producer":a.get(n),"paired_host":b.get(n)} for n in sorted(a.keys()|b.keys()) if a.get(n)!=b.get(n)}
    return dict(producer_environment_matches=producer==replay_env,
                producer_image_version=producer["image_version"],
                paired_host_image_version=replay_env["image_version"],dependency_changes=changes,
                original_baseline_match_claimed=False,official_baseline=False)

def host_architecture():
    machine=os.uname().machine
    dpkg=subprocess.check_output(["dpkg","--print-architecture"],timeout=10,text=True).strip()
    req(machine=="x86_64" and dpkg=="amd64","wrong paired host architecture")
    return dict(machine=machine,dpkg_architecture=dpkg,kernel=os.uname().release)

def capture_pair_environment(path,host_path):
    bundle.capture_environment(path)
    host=host_architecture()
    host_path.write_text(json.dumps(host,sort_keys=True)+"\n")
    return dict(environment=json.loads(path.read_text()),host=host)

def same_pair_environment(before,current):
    req(current==before,"stock/candidate intra-pair environment drift")


def run(work,out):
    req((work/"seal.json").is_file() and not any(k in os.environ for k in ("GH_TOKEN","GITHUB_TOKEN","ACTIONS_ID_TOKEN_REQUEST_TOKEN")),"sealed credential-free runtime required")
    stock=work/"stock-package/stock";candidate=work/"candidate"
    install,oracle,env,rows,stock_evidence=verify_stock(stock)
    other=candidate/"install";other_rows=json.loads((candidate/"candidate-install-tree.json").read_text())
    req(bundle.tree_manifest(other)==other_rows,"candidate installed tree mismatch")
    out.mkdir(mode=0o700)
    (out/"producer-environment.json").write_text(json.dumps(env,sort_keys=True,indent=2)+"\n")
    pair=capture_pair_environment(out/"environment.json",out/"host-architecture.json")
    delta=producer_environment_delta(env,pair["environment"])
    (out/"producer-environment-delta.json").write_text(json.dumps(delta,sort_keys=True,indent=2)+"\n")
    def check_environment(tag):
        current=capture_pair_environment(out/(tag+"-environment.json"),out/(tag+"-host.json"))
        same_pair_environment(pair,current)
    for bits in (32,64):
        check_environment(f"stock-pe{bits}-before")
        a=observed_lane(install,oracle,work/f"stock-pe{bits}",out/f"stock-pe{bits}",bits)
        check_environment(f"stock-pe{bits}-after")
        check_environment(f"candidate-pe{bits}-before")
        b=observed_lane(other,oracle,work/f"candidate-pe{bits}",out/f"candidate-pe{bits}",bits)
        check_environment(f"candidate-pe{bits}-after")
        req(verify_stock(stock)[3:]==(rows,stock_evidence) and bundle.tree_manifest(other)==other_rows,"runtime or oracle evidence drift")
        report=compare(a,b)
        report["producer_environment_matches"]=delta["producer_environment_matches"]
        report["original_baseline_match_claimed"]=False
        report["paired_environment_checks"]="stock and candidate pre/post snapshots identical"
        report["producer_environment_delta_sha256"]=runtime.sha(out/"producer-environment-delta.json")
        (out/f"comparison-pe{bits}.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    # Regardless of observed deltas, do not turn an unsigned diagnostic green.
    return 2

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("mode",choices=("seal","run"))
    p.add_argument("work",type=Path);p.add_argument("out",type=Path,nargs="?");a=p.parse_args()
    req(os.environ.get("GITHUB_REF")==BRANCH and os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted","diagnostic hosted branch only")
    if a.mode=="seal":seal(a.work)
    else:sys.exit(run(a.work,a.out))
