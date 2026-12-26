#!/usr/bin/env python3
"""Validate exact complete pristine B2 reports; never execute bundled content."""
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tarfile

import runtime
cmp = runtime.cmp

SOURCE = "9375e13e1e0d25bed4aa7b3eaf318def8bcc74bd"
TREE = "d7b6571c0ca8736590d5d74e84922d2b3ce32201"
ARCHIVE_SHA = "6d3e6eb73c50318f516d559bc47bfb30226fceaba43e63a8154522fc63368260"
HERE = Path(__file__).resolve().parent
POLICY_FILES = ("runtime.py","xorg.conf","fvwm.conf","boot-probe.c","deps.sh")
MAX_MEMBER = 300 * 1024 * 1024
MAX_TOTAL = 900 * 1024 * 1024
META = {"source.txt","oracle-SHA256SUMS","config.log","dpkg.tsv","environment.json",
        "install-tree.json","archive-sha256.txt","producer-context.json"}
ORACLES = {"winetest-i386.exe","winetest-x86_64.exe","boot-32.exe","boot-64.exe"}
COMMON = {"Xorg.log","Xorg.console.log","xdpyinfo.txt","fvwm.log","wm.txt","pulse.log",
          "pulse-info.txt","preflight-boot.log","test-boot.log","extract.log",
          "winetest.log","winetest.xml","winetest-console.log","cleanup.json","quiescence.json","receipt.json"}
LANE = COMMON | {m+"-list.log" for m in runtime.MODULES} | {
    f"{name}-{i}-{action}.log" for name,i in (("preflight",1),("preflight",2),
            ("test",3),("test",4)) for action in ("kill","wait")}
EXPECTED = {"metadata/"+x for x in META} | {"oracle/"+x for x in ORACLES} | {
    f"pe{bits}/{x}" for bits in (32,64) for x in LANE}
MANIFEST="manifest.json"


def req(ok, message):
    if not ok:
        raise ValueError(message)


def member_cap(name):
    return MAX_MEMBER if name.startswith("oracle/winetest-") else 64 * 1024 * 1024


def sha(p):
    return runtime.sha(p)


def tree_manifest(root):
    rows=[]
    for path in sorted(root.rglob("*")):
        relative=str(path.relative_to(root))
        mode=path.lstat().st_mode
        if stat.S_ISLNK(mode):
            target=os.readlink(path)
            req(not target.startswith("/") and path.resolve().is_relative_to(root),
                "external install symlink")
            rows.append([relative,oct(stat.S_IMODE(mode)),"link",target])
        elif stat.S_ISREG(mode):
            rows.append([relative,oct(stat.S_IMODE(mode)),"file",sha(path)])
        elif not stat.S_ISDIR(mode):
            raise ValueError("special install path")
    req(len(rows)>1000, "not full Wine install tree")
    return rows


def producer_context():
    return {key:os.environ[key] for key in ("GITHUB_REPOSITORY","GITHUB_REPOSITORY_ID",
            "GITHUB_SHA","GITHUB_REF","GITHUB_RUN_ID","GITHUB_RUN_ATTEMPT",
            "GITHUB_EVENT_NAME","GITHUB_WORKFLOW_REF")}


def validate_context(c):
    req(c.get("GITHUB_REPOSITORY")=="CaskPort/wine"
        and c.get("GITHUB_REPOSITORY_ID")=="1389904798"
        and c.get("GITHUB_REF")=="refs/heads/dot/diag-wine30-b2-pristine"
        and c.get("GITHUB_WORKFLOW_REF")=="CaskPort/wine/.github/workflows/b2-pristine.yml@refs/heads/dot/diag-wine30-b2-pristine"
        and c.get("GITHUB_RUN_ATTEMPT")=="1" and c.get("GITHUB_EVENT_NAME")=="push"
        and len(c.get("GITHUB_SHA",""))==40 and c.get("GITHUB_RUN_ID","").isdecimal(),
        "invalid producer context")


def policy_hashes():
    return {**{f:sha(HERE/f) for f in POLICY_FILES}, "scripts/compare-winetest.py":sha(runtime.COMPARATOR)}


def capture_environment(target):
    env=dict(image_os=os.environ.get("ImageOS"),image_version=os.environ.get("ImageVersion"),
             runner=os.environ.get("RUNNER_ENVIRONMENT"),
             policy=policy_hashes(),
             dependencies=subprocess.check_output(
                 ["dpkg-query","-W","-f=${Package}:${Architecture}\t${Version}\n"],
                 timeout=30).decode().splitlines())
    req(env["image_os"] and env["image_version"] and env["runner"]=="github-hosted",
        "unknown hosted runner image")
    env["dependencies"].sort()
    target.write_text(json.dumps(env,sort_keys=True,indent=2)+"\n")


def check_lane(root,bits,install_rows):
    d=root/f"pe{bits}"
    report=json.loads((d/"receipt.json").read_text())
    exe=root/"oracle"/("winetest-i386.exe" if bits==32 else "winetest-x86_64.exe")
    boot=root/"oracle"/f"boot-{bits}.exe"
    runtime.pe(exe,bits)
    runtime.pe(boot,bits)
    req(report["bits"]==bits and report["oracle_sha256"]==sha(exe) and
        report["boot_sha256"]==sha(boot) and report["filters"]==runtime.FILTERS and
        report["raw_sha256"]==sha(d/"winetest.log") and report["xml_sha256"]==sha(d/"winetest.xml")
        and report["cleanup_known_clean"] is True and report["hives_persisted"] is True
        and report["display"]=="Xorg dummy 1280x720 dpi96 / fvwm / XTEST"
        and report["gecko_mono"]=="disabled" and report["pulse"]=="isolated b2null"
        and report["locale"]=="C.UTF-8" and report["per_test_timeout"]==120,
        "inconsistent runtime receipt")
    install={r[0]:r for r in install_rows}
    for key,path in (("wine_sha256","bin/wine"),("server_sha256","bin/wineserver")):
        import posixpath
        seen=set()
        while install[path][2]=="link":
            req(path not in seen,"cyclic install link")
            seen.add(path)
            path=posixpath.normpath(posixpath.join(posixpath.dirname(path),install[path][3]))
            req(path in install and not path.startswith("../"),"external/missing install link")
        req(install[path][2]=="file" and report[key]==install[path][3], "install receipt mismatch")
    req(json.loads((d/"cleanup.json").read_text())=={"known_clean":True},"unknown cleanup")
    q=json.loads((d/"quiescence.json").read_text())
    req(isinstance(q,list) and len(q)==4 and
        all(set(x)=={"tag","kill_exit","wait_exit","lock_unowned","owned_groups_gone"}
            and x["tag"]==tag and type(x["kill_exit"]) is int and x["kill_exit"] in (0,1)
            and type(x["wait_exit"]) is int and x["wait_exit"]==0
            and x["lock_unowned"] is True and x["owned_groups_gone"] is True
            for x,tag in zip(q,("preflight-1","preflight-2","test-3","test-4"))),
        "invalid/missing prefix quiescence proof")
    for name in ("preflight","test"):
        req((d/(name+"-boot.log")).read_text().splitlines().count(f"wow64-probe-ok:{bits}")==1,
            "missing boot evidence")
    req(set(report["modules"])==runtime.MODULES,"missing module inventory")
    for m in runtime.MODULES:
        req(report["modules"][m]["names"]==runtime.inventory(d/(m+"-list.log"),m),
            "inventory mismatch")
        req(len(report["modules"][m]["sha256"])==64, "missing embedded module identity")
    req(report["raw_summaries"]==runtime.raw_check(d/"winetest.log",cmp.parse(d/"winetest.xml"),report["exit"]), "raw summary receipt mismatch")
    return report


def validate(root, expected_manifest=None):
    paths=list(root.rglob("*"))
    req(all(not p.is_symlink() for p in paths),"bundle symlink")
    files={str(p.relative_to(root)) for p in paths if not p.is_dir()}
    req(files == EXPECTED | ({MANIFEST} if expected_manifest is not None else set()),
        "bundle member inventory")
    total=0
    for name in files:
        p=root/name
        req(p.is_file() and not p.is_symlink() and p.stat().st_size<=member_cap(name),"bad member")
        total+=p.stat().st_size
    req(total<=MAX_TOTAL,"bundle size")
    req((root/"metadata/source.txt").read_text().splitlines()==[SOURCE,TREE],
        "wrong pristine source")
    req((root/"metadata/archive-sha256.txt").read_text().strip()==ARCHIVE_SHA,"wrong archive pin")
    wanted = "".join(f"{sha(root/'oracle'/name)}  {name}\n"
                     for name in ("winetest-i386.exe","winetest-x86_64.exe"))
    req((root/"metadata/oracle-SHA256SUMS").read_text()==wanted,"shared oracle checksum mismatch")
    env=json.loads((root/"metadata/environment.json").read_text())
    req(env["policy"]==policy_hashes()
        and env["runner"]=="github-hosted" and env["image_os"] and env["image_version"],
        "environment/policy mismatch")
    req((root/"metadata/dpkg.tsv").read_text().splitlines()==env["dependencies"],"package drift")
    install_rows=json.loads((root/"metadata/install-tree.json").read_text())
    req(isinstance(install_rows,list) and len(install_rows)>1000
        and len({r[0] for r in install_rows})==len(install_rows),"invalid install tree receipt")
    receipts=[check_lane(root,bits,install_rows) for bits in (32,64)]
    hashes={name:sha(root/name) for name in sorted(EXPECTED)}
    context=json.loads((root/"metadata/producer-context.json").read_text())
    validate_context(context)
    material=dict(schema=1,source=SOURCE,tree=TREE,archive_sha256=ARCHIVE_SHA,producer_context=context,
                  files=hashes,environment=env,receipts=receipts)
    if expected_manifest is not None:
        req(expected_manifest==material,"manifest mismatch")
    return material


def archive_create(root,out):
    manifest=validate(root)
    (root/MANIFEST).write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    with out.open("xb") as raw,gzip.GzipFile(filename="",mode="wb",fileobj=raw,mtime=0) as z:
        with tarfile.open(fileobj=z,mode="w|",format=tarfile.PAX_FORMAT) as t:
            for name in sorted(EXPECTED|{MANIFEST}):
                p=root/name
                info=tarfile.TarInfo(name)
                info.size=p.stat().st_size
                info.mode=0o644
                with p.open("rb") as f:
                    t.addfile(info,f)


def archive_verify(archive,out):
    req(archive.stat().st_size<=MAX_TOTAL,"compressed archive size")
    out.mkdir(mode=0o700)
    with tarfile.open(archive,"r:gz") as t:
        entries={}
        total=0
        for info in t:
            req(info.name in EXPECTED|{MANIFEST} and info.name not in entries
                and info.isfile() and 0<=info.size<=member_cap(info.name),"unsafe archive entry")
            total+=info.size
            req(total<=MAX_TOTAL,"archive size limit")
            entries[info.name]=info
            p=out/info.name
            p.parent.mkdir(parents=True,exist_ok=True)
            with t.extractfile(info) as source,p.open("xb") as dest:
                import shutil
                shutil.copyfileobj(source,dest)
    req(set(entries)==EXPECTED|{MANIFEST},"archive member inventory")
    return validate(out,json.loads((out/MANIFEST).read_text()))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("environment","context","install","create","verify","verify-current"))
    p.add_argument("paths",type=Path,nargs="+")
    a=p.parse_args()
    if a.mode=="environment":
        req(len(a.paths)==1,"environment args")
        capture_environment(a.paths[0])
    elif a.mode=="context":
        req(len(a.paths)==1,"context args")
        context=producer_context()
        validate_context(context)
        a.paths[0].write_text(json.dumps(context,sort_keys=True)+"\n")
    elif a.mode=="install":
        req(len(a.paths)==2,"install args")
        a.paths[1].write_text(json.dumps(tree_manifest(a.paths[0]),sort_keys=True)+"\n")
    elif a.mode=="create":
        req(len(a.paths)==2,"create args")
        archive_create(*a.paths)
    else:
        req(len(a.paths)==2,"verify args")
        material=archive_verify(*a.paths)
        if a.mode=="verify-current":
            req(material["producer_context"]==producer_context(),"signing run mismatch")


if __name__=="__main__":
    main()
