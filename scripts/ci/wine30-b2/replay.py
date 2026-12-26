#!/usr/bin/env python3
"""Authenticate existing #78 producer archive for unsigned diagnostics."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

import bundle
import runtime
cmp = runtime.cmp

HERE=Path(__file__).resolve().parent


def module(name, file):
    spec=importlib.util.spec_from_file_location(name,HERE/file)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


attest=module("attest","verify-attestation.py")
product=module("product","seal-product78.py")


def req(ok,msg):
    if not ok:
        raise ValueError(msg)


def download(artifact_id,path):
    with path.open("xb") as f:
        subprocess.run(["gh","api","--hostname","github.com",
                        f"repos/CaskPort/wine/actions/artifacts/{artifact_id}/zip"],
                       check=True,timeout=240,stdout=f)


def seal_candidate(p,work):
    p=product.validate_pins(p)
    run=attest.api(f"repos/CaskPort/wine/actions/runs/{p['run_id']}")
    job=attest.api(f"repos/CaskPort/wine/actions/jobs/{p['job_id']}")
    merge=attest.api(f"repos/CaskPort/wine/git/commits/{p['merge']}")
    product.run_verify(run,job,merge,p)
    files={}
    for kind, row in p["artifacts"].items():
        path=work/(kind+".zip")
        meta=attest.api(f"repos/CaskPort/wine/actions/artifacts/{row['id']}")
        download(row["id"],path)
        product.artifact_verify(kind,meta,path,p)
        files[kind]=path
    product.boot_verify(files["boot"],p)
    with zipfile.ZipFile(files["boot"]) as z:
        for n in ("boot-step.log","pe32.log","pe64.log","tested-SHA256SUMS"):
            (work/("producer-"+n)).write_bytes(z.read(n))
    package=work/"package"
    product.package_verify(files["candidate"],package,p)
    files["candidate"].unlink()
    data=work/"install.tar"
    subprocess.run(["zstd","-dq","-o",str(data),str(package/product.ARCHIVE)],
                   check=True,timeout=180)
    req(data.stat().st_size<4*1024**3,"unpacked Wine archive too large")
    install=work/"install"
    install.mkdir(mode=0o700)
    with tarfile.open(data,"r:") as t:
        total=0
        names=set()
        for member in t:
            name=member.name
            req(name not in names and (member.isfile() or member.isdir() or member.issym()
                or member.islnk()),"duplicate/special Wine archive member")
            names.add(name)
            total+=member.size
            req(total<4*1024**3,"Wine archive expansion cap")
        t.extractall(install,filter="data")
    data.unlink()
    # The archive is already pinned by outer/inner hash and producer boot. A
    # complete installed manifest binds candidate receipt to this exact tree.
    rows=bundle.tree_manifest(install)
    (work/"candidate-install-tree.json").write_text(json.dumps(rows,separators=(",",":"))+"\n")

