#!/usr/bin/env python3
"""Build-free protocol regeneration audit (A2), on an isolated tracked source snapshot."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

OUTPUTS = ("include/wine/server_protocol.h", "server/request_trace.h",
           "server/request_handlers.h")
GENERATOR = "tools/make_requests"
APPLY = "scripts/apply-patches.sh"
# Reviewed exact executable versions, before and after the enabled valve-build patch.
GENERATORS = {
    "a53c4b0bf683e64f8dc4d3488609a9fce11f375d59c002539111f4c8fce0cac2",
    "21ade5c8de1bdc489de0026f95de1baca91ed96edd3b9751d74c38b9b26f2ca9",
}
APPLY_SHA256 = "04088d82a5365f0840be0bc8b47e997c7a00c3b0fd96df2dc3decc90e198e779"


class AuditError(RuntimeError):
    pass


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def regular(root, name):
    rel = Path(name)
    p = root / rel
    if rel.is_absolute() or ".." in rel.parts or not p.is_file() or any(
        (root / Path(*rel.parts[:n])).is_symlink() for n in range(1, len(rel.parts)+1)
    ):
        raise AuditError(f"not a regular source file: {name}")
    return p


def input_names(root):
    paths = sorted(p.name for p in (root / "server").glob("*.c") if p.name != "trace.c")
    if not paths or any(not re.fullmatch(r"[a-zA-Z0-9_.-]+\.c", n) for n in paths):
        raise AuditError("unexpected or empty server C input inventory")
    return [GENERATOR, "server/protocol.def", *[f"server/{n}" for n in paths]]


def inventory(root):
    rows = {n: sha(regular(root,n)) for n in input_names(root)}
    raw = json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()
    return rows, hashlib.sha256(raw).hexdigest()


def export_inputs(src, dst):
    for name in (*input_names(src), *OUTPUTS):
        origin = regular(src, name)
        target = dst / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origin, target)


def snapshot(root):
    return {name: sha(regular(root,name)) for name in OUTPUTS}


def clean_env(home, seed="0"):
    return {"PATH":"/usr/bin:/bin", "HOME":str(home), "LC_ALL":"C", "TZ":"UTC",
            "PERL_HASH_SEED":seed, "PERL_PERTURB_KEYS":"2",
            "GIT_CONFIG_NOSYSTEM":"1", "GIT_CONFIG_GLOBAL":"/dev/null"}


def command(argv, cwd, env, timeout):
    result = subprocess.run(argv, cwd=cwd, env=env, timeout=timeout,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if result.returncode:
        raise AuditError(f"{argv[0]} failed ({result.returncode}): {result.stdout[-2000:]}")
    return result.stdout


def audit(src):
    before = snapshot(src)
    inputs, digest = inventory(src)
    if inputs[GENERATOR] not in GENERATORS:
        raise AuditError(f"unreviewed generator digest: {inputs[GENERATOR]}")
    with tempfile.TemporaryDirectory(prefix="wine-generated-inputs-") as tmp:
        parent = Path(tmp)
        twins = [parent / "one", parent / "two"]
        for twin in twins:
            export_inputs(src, twin)
        results = []
        for twin, seed in zip(twins, ("0","123456789")):
            command(["/usr/bin/perl", GENERATOR], twin, clean_env(parent,seed), 15)
            if inventory(twin)[0] != inputs or any((twin/(n+".new")).exists() for n in OUTPUTS):
                raise AuditError("generator changed inputs or left incomplete output")
            results.append(snapshot(twin))
        command(["/usr/bin/perl", GENERATOR], twins[0], clean_env(parent,"99"), 15)
        fixed = snapshot(twins[0]) == results[0]
        if inventory(twins[0])[0] != inputs or any((twins[0]/(n+".new")).exists() for n in OUTPUTS):
            raise AuditError("second generation changed inputs or left incomplete output")
    return {"input_sha256":digest, "input_files":inputs,
            "generator_sha256":inputs[GENERATOR], "deterministic":results[0]==results[1],
            "fixed_point":fixed, "outputs":{n:{"before":before[n],"generated":results[0][n]}
                                               for n in OUTPUTS}}


def classify(result, known):
    if not result["deterministic"]:
        return "nondeterministic"
    if not result["fixed_point"]:
        return "not-idempotent"
    if all(row["before"] == row["generated"] for row in result["outputs"].values()):
        return "consistent"
    keys = ("input_sha256","generator_sha256","outputs")
    if known and all(result[k] == known.get(k) for k in keys):
        return "known-deterministic-drift"
    return "new-deterministic-drift"


def git(repo, *args):
    return subprocess.check_output(["git","-C",str(repo),*args], text=True).strip()


def produce(repo, report, known_path):
    sha_commit = git(repo,"rev-parse","HEAD")
    report.update(source_sha=sha_commit, source_tree=git(repo,"rev-parse","HEAD^{tree}"),
                  patch_tree=git(repo,"rev-parse","HEAD:patches"))
    known = json.loads(known_path.read_text()) if known_path else None
    with tempfile.TemporaryDirectory(prefix="wine-generated-shadow-") as tmp:
        tmp = Path(tmp)
        tree = tmp / "source"
        tree.mkdir()
        with (tmp/"source.tar").open("xb") as archive:
            subprocess.run(["git","-C",str(repo),"archive","--format=tar",sha_commit],
                           stdout=archive,check=True,timeout=60)
        with tarfile.open(tmp/"source.tar") as archive:
            members=archive.getmembers()
            if any(not (x.isdir() or x.isfile()) for x in members):
                raise AuditError("source archive includes non-regular members")
            archive.extractall(tree,filter="data")
        (tmp/"source.tar").unlink()
        report["pristine"]=audit(tree)
        report["pristine"]["status"]=classify(report["pristine"],None)
        if sha(regular(tree,APPLY)) != APPLY_SHA256:
            raise AuditError("unreviewed apply-patches.sh; refusing execution")
        # Prevent series path traversal. Patch application itself uses strict git-apply.
        series = regular(tree,"patches/series.conf").read_text()
        names = [re.sub(r"\s+","",line.split("#",1)[0]) for line in series.splitlines()]
        names = [n for n in names if n]
        if not names or len(names)!=len(set(names)) or any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*",n) for n in names
        ):
            raise AuditError("invalid or empty enabled series")
        count=0
        for name in names:
            regular(tree,f"patches/{name}/definition")
            paths=list((tree/"patches"/name).glob("*.patch"))
            for p in paths:regular(tree,str(p.relative_to(tree)))
            count+=len(paths)
        if not count:
            raise AuditError("no enabled patches")
        # Execute a detached, reviewed copy: a patch cannot rewrite the running script.
        applied_script=tmp/"apply-patches.sh"
        shutil.copyfile(regular(tree,APPLY),applied_script)
        command(["/usr/bin/git","init","--quiet"],tree,clean_env(tmp),15)
        output=command(["/usr/bin/bash",str(applied_script),"--all"],tree,clean_env(tmp),180)
        if not re.search(rf"^applied: {len(names)} patchsets, {count} files to ",output,re.M):
            raise AuditError("incomplete cumulative patch application")
        report["applied_patchsets"]=len(names)
        report["applied_patch_files"]=count
        report["applied"]=audit(tree)
        report["applied"]["status"]=classify(report["applied"],known)
    if any(report[k]["status"] in ("nondeterministic","not-idempotent") for k in ("pristine","applied")):
        raise AuditError("generation reproducibility failed")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo",type=Path,default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--known",type=Path)
    parser.add_argument("--output",type=Path,required=True)
    a=parser.parse_args()
    report={"schema":1,"scope":"make_requests only","advisory":True}
    code=0
    try:
        produce(a.repo.resolve(),report,a.known)
    except (AuditError,OSError,ValueError,tarfile.TarError,subprocess.SubprocessError) as e:
        report["error"]=str(e)
        code=2
    a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    if code:
        print("Generated audit incomplete:",report["error"],file=sys.stderr)
    else:
        print("Generated audit:",report["pristine"]["status"],"->",report["applied"]["status"],
              "(report-only; no build or runtime claim)")
    return code


if __name__=="__main__":
    sys.exit(main())
