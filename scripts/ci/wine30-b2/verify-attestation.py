#!/usr/bin/env python3
"""Strict B2 producer artifact verification; no caller-supplied attestations."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import stat
import zipfile

REPO = "CaskPort/wine"
WORKFLOW = ".github/workflows/b2-pristine.yml"
SOURCE_REF = "refs/heads/dot/diag-wine30-b2-pristine"
PREDICATE = "https://slsa.dev/provenance/v1"
SUBJECT = "baseline.tar.gz"
UPSTREAM = "9375e13e1e0d25bed4aa7b3eaf318def8bcc74bd"
UPSTREAM_TREE = "d7b6571c0ca8736590d5d74e84922d2b3ce32201"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def checked_pins(p):
    for k in ("repository_id", "workflow_id", "run_id", "attempt", "build_job_id",
              "sign_job_id", "artifact_id", "artifact_bytes", "subject_bytes"):
        require(type(p.get(k)) is int and p[k] > 0, f"invalid pin: {k}")
    for k, count in (("workflow_sha", 40), ("zip_sha256", 64), ("subject_sha256", 64)):
        require(isinstance(p.get(k), str) and bool(re.fullmatch(r"[0-9a-f]{" + str(count) + "}", p[k])),
                f"invalid pin: {k}")
    require(p["build_job_id"] != p["sign_job_id"], "distinct jobs required")
    require(0 < p["subject_bytes"] < p["artifact_bytes"] < 950 * 1024 * 1024, "artifact size bounds")
    return p


def verify_metadata(p, run, jobs, artifact):
    require(isinstance(run.get("repository"), dict) and isinstance(artifact.get("workflow_run"), dict), "missing repository/run identity")
    require(run.get("id") == p["run_id"] and run.get("run_attempt") == p["attempt"]
            and run.get("workflow_id") == p["workflow_id"] and run.get("head_sha") == p["workflow_sha"]
            and run.get("head_branch") == SOURCE_REF.removeprefix("refs/heads/")
            and run.get("path") == WORKFLOW and run.get("event") == "push"
            and run.get("conclusion") == "success" and run.get("status") == "completed"
            and run.get("repository", {}).get("id") == p["repository_id"],
            "unexpected producer run")
    require(jobs.get("total_count") == 2 and len(jobs.get("jobs", [])) == 2,
            "expected exactly two producer jobs")
    for name, job_id, steps in (
        ("Build and test pristine Wine", p["build_job_id"],
         ["Check immutable pristine checkout", "Build unpatched WOW64",
          "Run pristine JUnit reports", "Upload pristine bundle", "Record artifact ID and digest"]),
        ("Attest pristine bundle", p["sign_job_id"],
         ["Download exact producer artifact", "Check sealed pristine bundle", "Attest pristine bundle"]),
    ):
        matches = [j for j in jobs["jobs"] if j.get("id") == job_id]
        require(len(matches) == 1, f"missing exact job: {name}")
        job = matches[0]
        require(job.get("name") == name and job.get("run_id") == p["run_id"]
                and job.get("run_attempt") == p["attempt"] and job.get("head_sha") == p["workflow_sha"]
                and job.get("status") == "completed" and job.get("conclusion") == "success",
                f"unexpected job: {name}")
        for step in steps:
            same = [s for s in job.get("steps", []) if s.get("name") == step]
            require(len(same) == 1 and same[0].get("conclusion") == "success",
                    f"missing successful step: {step}")
    require(artifact.get("id") == p["artifact_id"] and artifact.get("expired") is False
            and artifact.get("name") == f"b2-pristine-{p['workflow_sha']}-{p['attempt']}"
            and artifact.get("size_in_bytes") == p["artifact_bytes"]
            and artifact.get("digest") == "sha256:" + p["zip_sha256"]
            and artifact.get("workflow_run", {}).get("id") == p["run_id"]
            and artifact.get("workflow_run", {}).get("head_sha") == p["workflow_sha"]
            and artifact.get("workflow_run", {}).get("repository_id") == p["repository_id"],
            "unexpected artifact metadata")


def verify_signed_cert(p, verified):
    uri = f"https://github.com/{REPO}/{WORKFLOW}@{SOURCE_REF}"
    run_uri = f"https://github.com/{REPO}/actions/runs/{p['run_id']}/attempts/{p['attempt']}"
    expected = {
        "issuer": "https://token.actions.githubusercontent.com",
        "subjectAlternativeName": uri, "buildSignerURI": uri,
        "buildSignerDigest": p["workflow_sha"],
        "sourceRepositoryURI": f"https://github.com/{REPO}",
        "sourceRepositoryIdentifier": str(p["repository_id"]),
        "sourceRepositoryDigest": p["workflow_sha"], "sourceRepositoryRef": SOURCE_REF,
        "buildConfigURI": uri, "buildConfigDigest": p["workflow_sha"],
        "runInvocationURI": run_uri, "buildTrigger": "push",
        "runnerEnvironment": "github-hosted", "sourceRepositoryVisibilityAtSigning": "public",
    }
    require(isinstance(verified, list), "invalid gh verification result")
    for entry in verified:
        result = entry.get("verificationResult", {})
        cert = result.get("signature", {}).get("certificate", {})
        if any(cert.get(k) != value for k, value in expected.items()):
            continue
        statement = result.get("statement", {})
        if statement.get("predicateType") != PREDICATE:
            continue
        if not result.get("verifiedTimestamps"):
            continue
        if statement.get("subject") != [{"name": SUBJECT, "digest": {"sha256": p["subject_sha256"]}}]:
            continue
        return
    raise ValueError("no cryptographically verified certificate with the exact invocation and subject")


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True,
                          timeout=180).stdout


def api(path):
    return json.loads(gh("api", "--hostname", "github.com", path))


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def verify(p, zip_path, subject_path):
    run = api(f"repos/{REPO}/actions/runs/{p['run_id']}")
    jobs = api(f"repos/{REPO}/actions/runs/{p['run_id']}/attempts/{p['attempt']}/jobs?per_page=100")
    artifact = api(f"repos/{REPO}/actions/artifacts/{p['artifact_id']}")
    verify_metadata(p, run, jobs, artifact)
    log = gh("api", "--hostname", "github.com",
             f"repos/{REPO}/actions/jobs/{p['build_job_id']}/logs").decode("utf-8")
    # The frozen workflow records this once with the actual upload action id.
    marker = f"B2_BUNDLE artifact_id={p['artifact_id']} sha256={p['subject_sha256']}"
    require(sum(line.rstrip().endswith(marker) for line in log.splitlines()
                if "##[command]" not in line) == 1, "missing/ambiguous upload job witness")
    require(zip_path.stat().st_size == p["artifact_bytes"] and sha(zip_path) == p["zip_sha256"],
            "outer ZIP seal mismatch")
    with zipfile.ZipFile(zip_path) as bundle:
        members = bundle.infolist()
        require(len(members) == 1 and members[0].filename == SUBJECT
                and members[0].file_size == p["subject_bytes"] and not members[0].is_dir()
                and ((members[0].external_attr >> 16) & 0o170000) in (0,stat.S_IFREG)
                and not members[0].flag_bits & 1, "unexpected ZIP members")
        # Copy only the known member to a new path; no arbitrary file unpacking.
        with bundle.open(members[0]) as src, subject_path.open("xb") as dst:
            import shutil
            shutil.copyfileobj(src, dst)
    require(sha(subject_path) == p["subject_sha256"], "subject seal mismatch")
    # Online API lookup validates current repository identity. No caller JSON
    # or offline untrusted root and no acceptance on cryptographic failure.
    verified = json.loads(gh("attestation", "verify", str(subject_path),
        "--hostname", "github.com", "--repo", REPO, "--signer-workflow", f"{REPO}/{WORKFLOW}",
        "--source-ref", SOURCE_REF, "--source-digest", p["workflow_sha"],
        "--signer-digest", p["workflow_sha"], "--deny-self-hosted-runners",
        "--cert-oidc-issuer", "https://token.actions.githubusercontent.com",
        "--predicate-type", PREDICATE, "--format", "json"))
    verify_signed_cert(p, verified)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewed-pins", required=True, type=Path)
    parser.add_argument("--downloaded-zip", required=True, type=Path)
    parser.add_argument("--new-subject-path", required=True, type=Path)
    a = parser.parse_args()
    try:
        p = checked_pins(json.loads(a.reviewed_pins.read_text()))
        verify(p, a.downloaded_zip, a.new_subject_path)
    except (ValueError, TypeError, AttributeError, OSError, KeyError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        print(f"B2 provenance verification failed: {type(exc).__name__}", file=sys.stderr)
        return 2
    print("B2 artifact cryptographic identity verified; report and source/environment validation still required.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
