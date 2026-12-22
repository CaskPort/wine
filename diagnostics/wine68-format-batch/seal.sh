#!/bin/bash
set -euo pipefail
umask 077
work="$RUNNER_TEMP/private68"
install="$RUNNER_TEMP/install68"
mkdir "$work" "$install"
api=repos/CaskPort/wine
read_api() { timeout --kill-after=3s 22s gh api --hostname github.com "$1"; }
readonly SOURCE_RUN=51070074818 SOURCE_JOB=157688120362 REPO_ID=1389904798
readonly SOURCE_HEAD=a91184eb5a5e231fee610e7bdc5abfe82071229a
readonly SOURCE_BASE=6412bf8f4074ee229683e0c9d69ae3b42361cbda
readonly SOURCE_MERGE=7c5962f9b9bfcccd6b3ed0af096e78cd3ad07396
readonly SOURCE_BRANCH=dot/wine59-mpeg1-parser-eos
export SOURCE_MERGE SOURCE_RUN
phase=source
read_api "$api/actions/runs/$SOURCE_RUN" >"$work/run.json"
jq -e --argjson run "$SOURCE_RUN" --argjson repo "$REPO_ID" \
  --arg head "$SOURCE_HEAD" --arg base "$SOURCE_BASE" --arg branch "$SOURCE_BRANCH" '
  .id == $run and .head_sha == $head and .head_branch == $branch and .run_attempt == 1 and
  .repository.id == $repo and .head_repository.id == $repo and .event == "pull_request" and
  .path == ".github/workflows/build.yml" and .workflow_id == 400219039 and
  .status == "completed" and .conclusion == "failure" and
  ([.pull_requests[] | select(.number == 68 and .head.sha == $head and .head.ref == $branch and
   .head.repo.id == $repo and .base.sha == $base and .base.ref == "sync/20261212-9375e13e1e0" and
   .base.repo.id == $repo)] | length) == 1
' "$work/run.json" >/dev/null
read_api "$api/git/commits/$SOURCE_MERGE" >"$work/merge.json"
jq -e --arg head "$SOURCE_HEAD" --arg base "$SOURCE_BASE" --arg merge "$SOURCE_MERGE" '
  .sha == $merge and .tree.sha == "fee71d8db12eb533c95cb0549ba004b33ad82252" and
  .verification.verified and ([.parents[].sha] == [$base, $head])
' "$work/merge.json" >/dev/null
read_api "$api/actions/jobs/$SOURCE_JOB" >"$work/job.json"
jq -e --argjson job "$SOURCE_JOB" --argjson run "$SOURCE_RUN" --arg head "$SOURCE_HEAD" '
  def ok($name): ([.steps[] | select(.name == $name and .status == "completed" and .conclusion == "success")] | length) == 1;
  .id == $job and .run_id == $run and .run_attempt == 1 and .head_sha == $head and
  .name == "WOW64 build (i386,x86_64)" and .status == "completed" and .conclusion == "failure" and
  ok("Build") and ok("Package WOW64 candidate (M1a, not a release)") and ok("Upload unverified WOW64 candidate") and
  ok("Download the exact candidate from this workflow") and
  ([.steps[] | select(.name == "Smoke PE32 and PE64 in fresh prefixes (M1b, boot only)" and .status == "completed" and .conclusion == "failure")] | length) == 1 and ok("Upload WOW64 boot evidence")
' "$work/job.json" >/dev/null

fetch() {
  local id="$1" name="$2" bytes="$3" digest="$4" expires="$5" dest="$6"
  read_api "$api/actions/artifacts/$id" >"$dest.json"
  jq -e --argjson id "$id" --argjson bytes "$bytes" --arg digest "sha256:$digest" \
    --argjson repo "$REPO_ID" --argjson run "$SOURCE_RUN" --arg head "$SOURCE_HEAD" \
    --arg branch "$SOURCE_BRANCH" --arg name "$name" --arg expires "$expires" '
    .id == $id and .name == $name and .size_in_bytes == $bytes and .digest == $digest and
    .expired == false and .expires_at == $expires and ((.expires_at | fromdateiso8601) > now + 15*60) and
    .workflow_run.id == $run and .workflow_run.repository_id == $repo and
    .workflow_run.head_repository_id == $repo and .workflow_run.head_sha == $head and
    .workflow_run.head_branch == $branch
  ' "$dest.json" >/dev/null
  timeout --kill-after=5s 120s gh api --hostname github.com "$api/actions/artifacts/$id/zip" >"$dest"
  [[ "$(stat -c '%s' "$dest")" == "$bytes" ]]
  printf '%s  %s\n' "$digest" "$dest" | sha256sum --strict --check --status -
}
phase=boot-zip
fetch 17553555358 "wow64-boot-log-$SOURCE_MERGE-1" 866 \
  bf564a1acb66ae021fd01e449c85356b2311527000a6089528416c63678ce71b \
  2026-12-29T13:41:05Z "$work/boot.zip"
phase=candidate-zip
fetch 17552996729 "wow64-candidate-$SOURCE_MERGE-1" 521085791 \
  fd39dde14e271c7d7286b52e30195ccb77c5ffaccd90b02cbc331e7d544a418d \
  2026-12-29T13:40:33Z "$work/candidate.zip"
unset GH_TOKEN GITHUB_TOKEN

phase=members-and-inner-seal
timeout --kill-after=5s 65s python3 - "$work" <<'PY_SEAL'
import hashlib
import os
import re
import shutil
import stat
import sys
import zipfile
from pathlib import Path

work = Path(sys.argv[1])
name = "wine-wow64.tar.zst"

def require(ok):
    if not ok:
        raise ValueError("archive seal check failed")

def check_members(z, expected):
    members = z.infolist()
    require(len(members) == len(expected) and {m.filename for m in members} == set(expected))
    for member in members:
        mode = (member.external_attr >> 16) & 0o170000
        require(not member.is_dir() and mode in {0, stat.S_IFREG} and not (member.flag_bits & 1))
        require(0 < member.file_size <= expected[member.filename])

with zipfile.ZipFile(work / "boot.zip") as boot:
    check_members(boot, {"boot-step.log": 30000, "pe32.log": 8192, "pe64.log": 8192,
                         "tested-SHA256SUMS": 128})
    for bits in (32, 64):
        require(boot.read(f"pe{bits}.log").splitlines().count(f"wow64-probe-ok:{bits}".encode()) == 1)
    tested = boot.read("tested-SHA256SUMS")
    match = re.fullmatch(rb"([0-9a-f]{64})  wine-wow64\.tar\.zst\n", tested)
    require(match is not None)
    summary = boot.read("boot-step.log").splitlines()
    require(all(summary.count(f"PASS PE{n} (fresh prefix)".encode()) == 1 for n in (32, 64)))

with zipfile.ZipFile(work / "candidate.zip") as candidate:
    check_members(candidate, {"BUILD-INFO.txt": 8192, "SHA256SUMS": 128, name: 600_000_000})
    require(candidate.read("SHA256SUMS") == tested)
    info = candidate.read("BUILD-INFO.txt").decode("utf-8").splitlines()
    for key, expected in {"source_sha": os.environ["SOURCE_MERGE"], "repository": "CaskPort/wine",
                          "source_ref": "refs/pull/68/merge", "run_id": os.environ["SOURCE_RUN"],
                          "run_attempt": "1", "runtime_gate": "not_run",
                          "patch_tree_sha": "d6aad58b38b4061961318ae14930f6cd3608a09e",
                          "series_sha256": "4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3"}.items():
        require([line for line in info if line.startswith(f"{key}=")] == [f"{key}={expected}"])
    with candidate.open(name) as src, (work / name).open("xb") as dst:
        shutil.copyfileobj(src, dst, 1024 * 1024)
    with (work / name).open("rb") as archive:
        require(hashlib.file_digest(archive, "sha256").hexdigest().encode() == match[1])
    (work / "inner.sha256").write_bytes(match[1] + b"\n")
PY_SEAL

phase=safe-payload
# Python's data extraction filter rejects escaping links and special files.
timeout --kill-after=5s 70s zstd -dq -o "$work/payload.tar" -- "$work/wine-wow64.tar.zst"
timeout --kill-after=5s 55s python3 - "$work/payload.tar" "$install" <<'PY_TAR'
import sys
import tarfile
with tarfile.open(sys.argv[1], "r:") as tar:
    tar.extractall(path=sys.argv[2], filter="data")
PY_TAR
[[ -x "$install/bin/wine" && -x "$install/bin/wineserver" &&
   -s "$install/lib/wine/x86_64-unix/winewayland.so" ]]
[[ $(cat "$work/inner.sha256") == d7e71e3ca88256548a068647d872f99ca7fb10d7a66b300110ca5244b783fb3d ]]
cp "$work/inner.sha256" "$RUNNER_TEMP/results/"
