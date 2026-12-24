#!/usr/bin/env python3
"""Read only the exact prior producer's sealed artifact, never rebuild it."""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import zipfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

REPO = "CaskPort/wine"
REPO_ID = 1389904798
RUN = 51609789685
JOB = 159518955904
WORKFLOW = 466889122
HEAD = "9fbbc8932cef3737de0992a6ba1f507a0d6a7b85"
PARENT = "06d903cb5935890f35198068c3a34dff383fb543"
TREE = "51d592b2b34fc67ee001bb95f414ea853aba356f"
PATCH_TREE = "bff50130185ef1f5370ba6c832b0b29279ac3ca3"
SERIES_SHA = "4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3"
BRANCH = "dot/diag-wine68-h264-dmo"
WORKFLOW_PATH = ".github/workflows/wine68-h264-dmo-build.yml"
ARTIFACT = 17779330599
ARTIFACT_BYTES = 521141196
ZIP_SHA = "4baf34fce7449c0e7b9e7fd64da2e9a9a82af4f74f5d2c1ed80a956c2fd59348"
EXPIRES = "2026-12-31T15:08:43Z"
INNER_SHA = "e3d27b7bc18252c3bde2bdad9f795b34e82df644102b5226c65863364c10f64c"
INNER_BYTES = 521140313
INFO_SHA = "aa22bc1db8ac24807ea89bb209aea9ec26c366f4409ef001b95dc44d85cc4e8e"
ARCHIVE = "wine-wow64.tar.zst"
SUMS = f"{INNER_SHA}  {ARCHIVE}\n".encode()
INFO = ("source_sha=" + HEAD + "\nsource_ref=refs/heads/" + BRANCH + "\nrepository=" + REPO
        + "\nworkflow=" + REPO + "/" + WORKFLOW_PATH + "@refs/heads/" + BRANCH
        + f"\nrun_id={RUN}\nrun_attempt=1\npatch_tree_sha={PATCH_TREE}"
        + f"\nseries_sha256={SERIES_SHA}\nruntime_gate=not_run\n").encode()
SUCCESS_STEPS = (
    "Checkout", "Require exact diagnostic branch and product patch", "Run PR tool fixture tests",
    "Install build dependencies", "Apply all patchsets",
    "Regenerate protocol headers (same as GE prep; autoreconf omitted: breaks top-level Makefile generation)",
    "Restore compiler cache", "Configure (WOW64)", "Build", "Package WOW64 candidate (M1a, not a release)",
    "Upload unverified WOW64 candidate", "Compiler cache stats", "Save compiler cache",
)
FAILURE_STEP = "Download the exact candidate from this workflow"
SKIPPED_STEPS = (
    "Smoke PE32 and PE64 in fresh prefixes (M1b, boot only)", "Upload WOW64 boot evidence",
    "Checkout the pinned independent media observers",
    "Execute baseline, additional formats and strict H264 DMO timestamp and drain replay",
    "Upload H264 DMO runtime evidence",
)

def require(ok, label):
    if not ok:
        raise ValueError("archive seal: " + label)

def hashfile(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def one_step(job, name, conclusion):
    steps = [s for s in job["steps"] if s["name"] == name]
    require(len(steps) == 1 and steps[0]["status"] == "completed"
            and steps[0]["conclusion"] == conclusion, "producer step: " + name)

def verify_metadata(run, commit, job, artifact, now=None):
    now = now or datetime.now(timezone.utc)
    require(run["id"] == RUN and run["head_sha"] == HEAD and run["head_branch"] == BRANCH
            and run["run_attempt"] == 1 and run["event"] == "push" and run["path"] == WORKFLOW_PATH
            and run["workflow_id"] == WORKFLOW and run["repository"]["id"] == REPO_ID
            and run["head_repository"]["id"] == REPO_ID
            and run["status"] == "completed" and run["conclusion"] == "failure"
            and not run["pull_requests"], "producer run")
    require(commit["sha"] == HEAD and commit["tree"]["sha"] == TREE
            and [p["sha"] for p in commit["parents"]] == [PARENT], "producer commit")
    require(job["id"] == JOB and job["run_id"] == RUN and job["run_attempt"] == 1
            and job["head_sha"] == HEAD and job["name"] == "WOW64 build (i386,x86_64)"
            and job["status"] == "completed" and job["conclusion"] == "failure", "producer job")
    for s in SUCCESS_STEPS:
        one_step(job, s, "success")
    one_step(job, FAILURE_STEP, "failure")
    for s in SKIPPED_STEPS:
        one_step(job, s, "skipped")
    require([s["name"] for s in job["steps"] if s["conclusion"] == "failure"] == [FAILURE_STEP],
            "unique failed producer step")
    a = artifact["workflow_run"]
    require(artifact["id"] == ARTIFACT and artifact["name"] == f"wow64-candidate-{HEAD}-1"
            and artifact["size_in_bytes"] == ARTIFACT_BYTES and artifact["digest"] == "sha256:" + ZIP_SHA
            and artifact["expired"] is False and artifact["expires_at"] == EXPIRES
            and datetime.fromisoformat(EXPIRES.replace("Z","+00:00")) > now + timedelta(minutes=15)
            and a["id"] == RUN and a["repository_id"] == REPO_ID and a["head_repository_id"] == REPO_ID
            and a["head_sha"] == HEAD and a["head_branch"] == BRANCH, "producer artifact")

def verify_package(package):
    expected = {"BUILD-INFO.txt", "SHA256SUMS", ARCHIVE}
    require({p.name for p in package.iterdir()} == expected, "package members")
    require(all(p.is_file() and not p.is_symlink() for p in package.iterdir()), "package regular files")
    require((package / "BUILD-INFO.txt").read_bytes() == INFO
            and hashfile(package / "BUILD-INFO.txt") == INFO_SHA, "producer BUILD-INFO")
    require((package / "SHA256SUMS").read_bytes() == SUMS, "inner manifest")
    require((package / ARCHIVE).stat().st_size == INNER_BYTES
            and hashfile(package / ARCHIVE) == INNER_SHA, "inner size/hash")

def extract_verified(zpath, package):
    require(zpath.stat().st_size == ARTIFACT_BYTES and hashfile(zpath) == ZIP_SHA, "ZIP size/hash")
    expected = {"BUILD-INFO.txt": len(INFO), "SHA256SUMS": len(SUMS), ARCHIVE: INNER_BYTES}
    with zipfile.ZipFile(zpath) as z:
        members = z.infolist()
        require(len(members) == len(expected) and {m.filename for m in members} == set(expected),
                "ZIP exact members")
        for m in members:
            mode = (m.external_attr >> 16) & 0o170000
            require(not m.is_dir() and mode in {0, stat.S_IFREG} and not (m.flag_bits & 1)
                    and m.file_size == expected[m.filename], "ZIP member " + m.filename)
        require(z.read("BUILD-INFO.txt") == INFO and z.read("SHA256SUMS") == SUMS, "ZIP manifest")
        package.mkdir(mode=0o700)
        for m in members:
            with z.open(m) as src, (package / m.filename).open("xb") as dest:
                shutil.copyfileobj(src, dest, 1024 * 1024)
    verify_package(package)

def api(endpoint, target, timeout):
    with target.open("xb") as f:
        subprocess.run(["gh", "api", "--hostname", "github.com", f"repos/{REPO}/{endpoint}"],
                       stdout=f, check=True, timeout=timeout)

def load_metadata(work):
    return [json.loads((work / (name + ".json")).read_text()) for name in ("run", "commit", "job", "artifact")]

def fetch(work, package):
    work.mkdir(mode=0o700)
    for n, e in (("run", f"actions/runs/{RUN}"), ("commit", f"git/commits/{HEAD}"),
                 ("job", f"actions/jobs/{JOB}"), ("artifact", f"actions/artifacts/{ARTIFACT}")):
        api(e, work / (n + ".json"), 30)
    verify_metadata(*load_metadata(work))
    api(f"actions/artifacts/{ARTIFACT}/zip", work / "candidate.zip", 180)
    extract_verified(work / "candidate.zip", package)
    print("PRODUCER_ARCHIVE_SEAL_PASS", HEAD, ARTIFACT, INNER_SHA)

def verify_replay(work, package, boot, evidence):
    verify_metadata(*load_metadata(work))
    verify_package(package)
    require((boot / "tested-SHA256SUMS").read_bytes() == SUMS, "boot used exact inner manifest")
    for bits in (32,64):
        require((boot / f"pe{bits}.log").read_text().splitlines().count(f"wow64-probe-ok:{bits}") == 1,
                f"PE{bits} success marker")
        require((boot / "boot-step.log").read_text().splitlines().count(f"PASS PE{bits} (fresh prefix)") == 1,
                f"PE{bits} boot step")
    for path in ("run.json", "commit.json", "job.json", "artifact.json"):
        shutil.copyfile(work / path, evidence / ("producer-" + path))
    for path in ("SHA256SUMS", "BUILD-INFO.txt"):
        shutil.copyfile(package / path, evidence / path)
    (evidence / "archive-seal.json").write_text(json.dumps({
        "producer": HEAD, "producer_run": RUN, "producer_artifact": ARTIFACT, "producer_zip": ZIP_SHA,
        "producer_status": "failure (artifact download only; package verified)",
        "inner": INNER_SHA, "size": INNER_BYTES, "consumer": os.environ["GITHUB_SHA"],
        "consumer_run": os.environ["GITHUB_RUN_ID"], "boot": "PE32 PE64",
        "probe_commit": "cc18010e138eb2e3c7fe24bf094fd204db257ff3"
    }, indent=2) + "\n")

if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "fetch":
        fetch(*map(Path, sys.argv[2:]))
    elif len(sys.argv) == 6 and sys.argv[1] == "verify-replay":
        verify_replay(*map(Path, sys.argv[2:]))
    else:
        raise SystemExit("usage: h264-archive-seal.py fetch PROVENANCE PACKAGE | verify-replay PROVENANCE PACKAGE BOOT EVIDENCE")
