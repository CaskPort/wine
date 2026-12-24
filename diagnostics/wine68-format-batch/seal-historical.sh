#!/bin/bash
# The archived build was already verified before PR #68's mutable association
# advanced. Preserve historical run/job/merge/artifact identity; independently
# validate the current PR association by canonical ID, repos and refs.
set -Eeuo pipefail
umask 077
api=repos/CaskPort/wine
read_api() { timeout --kill-after=3s 22s gh api --hostname github.com "$1"; }
readonly SOURCE_RUN=51321214284 SOURCE_JOB=158544663013 REPO_ID=1389904798
readonly SOURCE_HEAD=fa2fa9d5d0ebe5c736ab2aa2bce5697ecfe7281c
readonly SOURCE_BASE=6412bf8f4074ee229683e0c9d69ae3b42361cbda
readonly SOURCE_MERGE=4656c10125e51322945ac11eee74bf42f91806e8
readonly SOURCE_BRANCH=dot/wine59-mpeg1-parser-eos
readonly SOURCE_BASE_BRANCH=sync/20261212-9375e13e1e0
readonly SOURCE_PR=68 SOURCE_PR_ID=5789067166
export SOURCE_MERGE SOURCE_RUN

validate_run()
{
  jq -e --argjson run "$SOURCE_RUN" --argjson repo "$REPO_ID" \
    --arg head "$SOURCE_HEAD" --arg branch "$SOURCE_BRANCH" '
    .id == $run and .head_sha == $head and .head_branch == $branch and .run_attempt == 1 and
    .repository.id == $repo and .head_repository.id == $repo and .event == "pull_request" and
    .path == ".github/workflows/build.yml" and .workflow_id == 400219039 and
    .status == "completed" and .conclusion == "success"
  ' "$1" >/dev/null
}
validate_current_pr()
{
  jq -e --argjson id "$SOURCE_PR_ID" --argjson number "$SOURCE_PR" --argjson repo "$REPO_ID" \
    --arg branch "$SOURCE_BRANCH" --arg base_branch "$SOURCE_BASE_BRANCH" '
    .id == $id and .number == $number and
    .url == "https://api.github.com/repos/CaskPort/wine/pulls/68" and
    (.state == "open" or .state == "closed") and
    .head.repo.id == $repo and .base.repo.id == $repo and
    .head.repo.full_name == "CaskPort/wine" and .base.repo.full_name == "CaskPort/wine" and
    .head.ref == $branch and .base.ref == $base_branch and
    (.head.sha | test("^[0-9a-f]{40}$")) and (.base.sha | test("^[0-9a-f]{40}$"))
  ' "$1" >/dev/null
}
validate_association()
{
  # Run's .head_sha (immutable) was checked separately. The pull_requests
  # annotation is not historical: REST updates it when a PR head advances.
  # Accept only one canonical PR relationship and either the historical pair
  # or the exact, separately validated live pair. Any race/mixed pair fails.
  jq -e --slurpfile pr "$2" --argjson id "$SOURCE_PR_ID" --argjson number "$SOURCE_PR" \
    --argjson repo "$REPO_ID" --arg head "$SOURCE_HEAD" --arg base "$SOURCE_BASE" \
    --arg branch "$SOURCE_BRANCH" --arg base_branch "$SOURCE_BASE_BRANCH" '
    .pull_requests as $links |
    if ($links|type)!="array" or ($links|length)!=1 or ($pr|length)!=1 then error("association count mismatch")
    else $links[0] as $link |
      if $link.id!=$id or $link.number!=$number or
         $link.url!="https://api.github.com/repos/CaskPort/wine/pulls/68" or
         $link.head.repo.id!=$repo or $link.base.repo.id!=$repo or
         $link.head.ref!=$branch or $link.base.ref!=$base_branch
      then error("association identity/repo/ref mismatch")
      else
        (if $link.head.sha==$head and $link.base.sha==$base then "historical-pair"
         elif $link.head.sha==$pr[0].head.sha and $link.base.sha==$pr[0].base.sha then "current-pr-pair"
         else error("association pair mismatch: neither historical nor separately verified current pair") end) as $mode |
        {mode:$mode, immutable_head:$head, immutable_base:$base, pr_id:$id, pr_number:$number,
         association_head:$link.head.sha,association_base:$link.base.sha,
         current_pr_head:$pr[0].head.sha,current_pr_base:$pr[0].base.sha}
      end
    end
  ' "$1"
}
validate_merge()
{
  jq -e --arg head "$SOURCE_HEAD" --arg base "$SOURCE_BASE" --arg merge "$SOURCE_MERGE" '
    .sha == $merge and .tree.sha == "da0f8893c03f7a890d3e6ea25d570a369bd201f2" and
    ([.parents[].sha] == [$base, $head])
  ' "$1" >/dev/null
}
validate_job()
{
  jq -e --argjson job "$SOURCE_JOB" --argjson run "$SOURCE_RUN" --arg head "$SOURCE_HEAD" '
    def ok($name): ([.steps[] | select(.name == $name)] | length) == 1 and ([.steps[] | select(.name == $name and .status == "completed" and .conclusion == "success")] | length) == 1;
    .id == $job and .run_id == $run and .run_attempt == 1 and .head_sha == $head and
    .name == "WOW64 build (i386,x86_64)" and .status == "completed" and .conclusion == "success" and
    ok("Build") and ok("Package WOW64 candidate (M1a, not a release)") and
    ok("Upload unverified WOW64 candidate") and ok("Download the exact candidate from this workflow") and
    ok("Smoke PE32 and PE64 in fresh prefixes (M1b, boot only)") and ok("Upload WOW64 boot evidence")
  ' "$1" >/dev/null
}
validate_artifact()
{
  local file="$1" id="$2" name="$3" bytes="$4" digest="$5" expires="$6"
  jq -e --argjson id "$id" --argjson bytes "$bytes" --arg digest "sha256:$digest" \
    --argjson repo "$REPO_ID" --argjson run "$SOURCE_RUN" --arg head "$SOURCE_HEAD" \
    --arg branch "$SOURCE_BRANCH" --arg name "$name" --arg expires "$expires" '
    .id == $id and .name == $name and .size_in_bytes == $bytes and .digest == $digest and
    .expired == false and .expires_at == $expires and ((.expires_at | fromdateiso8601) > now + 15*60) and
    .workflow_run.id == $run and .workflow_run.repository_id == $repo and
    .workflow_run.head_repository_id == $repo and .workflow_run.head_sha == $head and
    .workflow_run.head_branch == $branch
  ' "$file" >/dev/null
}
# Deterministic metadata controls; never access GitHub or an archive.
self_test() (
  d="$(mktemp -d)"
  trap 'rm -rf "$d"' EXIT
  passed=0
  reject() {
    if "$@" >/dev/null 2>&1; then
      printf 'Unexpected metadata acceptance: %s\n' "$*" >&2
      exit 1
    fi
    ((++passed))
  }
  mutate() { jq "$2" "$1" >"$d/mutant"; }
  cat >"$d/pr.json" <<'JSON'
{"id":5789067166,"number":68,"url":"https://api.github.com/repos/CaskPort/wine/pulls/68","state":"open","head":{"sha":"176bd3343532804832e19c885643f075ea5bc794","ref":"dot/wine59-mpeg1-parser-eos","repo":{"id":1389904798,"full_name":"CaskPort/wine"}},"base":{"sha":"6412bf8f4074ee229683e0c9d69ae3b42361cbda","ref":"sync/20261212-9375e13e1e0","repo":{"id":1389904798,"full_name":"CaskPort/wine"}}}
JSON
  jq -n --slurpfile pr "$d/pr.json" '
    {id:51321214284,head_sha:"fa2fa9d5d0ebe5c736ab2aa2bce5697ecfe7281c",
     head_branch:"dot/wine59-mpeg1-parser-eos",run_attempt:1,repository:{id:1389904798},
     head_repository:{id:1389904798},event:"pull_request",path:".github/workflows/build.yml",
     workflow_id:400219039,status:"completed",conclusion:"success",pull_requests:[$pr[0]]}
  ' >"$d/current-run.json"
  jq --arg historical "$SOURCE_HEAD" '.pull_requests[0].head.sha=$historical' "$d/current-run.json" >"$d/historical-run.json"
  validate_run "$d/current-run.json"
  validate_run "$d/historical-run.json"
  validate_current_pr "$d/pr.json"
  [[ "$(validate_association "$d/current-run.json" "$d/pr.json" | jq -r .mode)" == "current-pr-pair" ]]
  [[ "$(validate_association "$d/historical-run.json" "$d/pr.json" | jq -r .mode)" == "historical-pair" ]]
  ((passed+=5))
  for expression in '.head_sha="176bd3343532804832e19c885643f075ea5bc794"'                     '.id+=1' '.run_attempt=2' '.head_repository.id+=1'                     '.conclusion="failure"' '.workflow_id+=1'; do
    mutate "$d/current-run.json" "$expression"
    reject validate_run "$d/mutant"
  done
  for expression in '.id+=1' '.number=69' '.head.repo.id+=1' '.base.repo.id+=1'                     '.head.ref="other"' '.base.ref="other"' '.head.sha="invalid"'; do
    mutate "$d/pr.json" "$expression"
    reject validate_current_pr "$d/mutant"
  done
  for expression in '.pull_requests[0].id+=1' '.pull_requests[0].number=69'                     '.pull_requests[0].head.repo.id+=1' '.pull_requests[0].base.ref="other"'                     '.pull_requests[0].head.sha="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"'                     '.pull_requests[0].base.sha="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"'                     '.pull_requests=[]' '.pull_requests+=[.pull_requests[0]]'; do
    mutate "$d/current-run.json" "$expression"
    reject validate_association "$d/mutant" "$d/pr.json"
  done
  # A PR advance between two API reads must not be treated as historical proof.
  mutate "$d/pr.json" '.head.sha="bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"'
  validate_current_pr "$d/mutant"
  reject validate_association "$d/current-run.json" "$d/mutant"
  cat >"$d/merge.json" <<'JSON'
{"sha":"4656c10125e51322945ac11eee74bf42f91806e8","tree":{"sha":"da0f8893c03f7a890d3e6ea25d570a369bd201f2"},"parents":[{"sha":"6412bf8f4074ee229683e0c9d69ae3b42361cbda"},{"sha":"fa2fa9d5d0ebe5c736ab2aa2bce5697ecfe7281c"}]}
JSON
  validate_merge "$d/merge.json"; ((++passed))
  for expression in '.sha="different"' '.tree.sha="different"' '.parents|=reverse'                     '.parents[1].sha="176bd3343532804832e19c885643f075ea5bc794"'; do
    mutate "$d/merge.json" "$expression"
    reject validate_merge "$d/mutant"
  done
  jq -n '
    {id:158544663013,run_id:51321214284,run_attempt:1,
     head_sha:"fa2fa9d5d0ebe5c736ab2aa2bce5697ecfe7281c",name:"WOW64 build (i386,x86_64)",
     status:"completed",conclusion:"success",
     steps:(["Build","Package WOW64 candidate (M1a, not a release)","Upload unverified WOW64 candidate",
       "Download the exact candidate from this workflow","Smoke PE32 and PE64 in fresh prefixes (M1b, boot only)",
       "Upload WOW64 boot evidence"]|map({name:.,status:"completed",conclusion:"success"}))}
  ' >"$d/job.json"
  validate_job "$d/job.json"; ((++passed))
  for expression in '.head_sha="176bd3343532804832e19c885643f075ea5bc794"' '.run_id+=1'                     '.id+=1' '.run_attempt=2' '.steps[0].conclusion="failure"'                     '.steps+=[.steps[0]]'; do
    mutate "$d/job.json" "$expression"
    reject validate_job "$d/mutant"
  done
  expires="$(date -u -d '+2 days' +%Y-%m-%dT%H:%M:%SZ)"
  digest=98476603b5a6dfbeb38ddcdd24ee3b8b1d7972421b041c2546b9e98eed45decf
  name="wow64-candidate-$SOURCE_MERGE-1"
  jq -n --arg expires "$expires" --arg digest "sha256:$digest" --arg name "$name" '
    {id:17658396706,name:$name,size_in_bytes:521234170,digest:$digest,expired:false,expires_at:$expires,
     workflow_run:{id:51321214284,repository_id:1389904798,head_repository_id:1389904798,
       head_sha:"fa2fa9d5d0ebe5c736ab2aa2bce5697ecfe7281c",head_branch:"dot/wine59-mpeg1-parser-eos"}}
  ' >"$d/artifact.json"
  validate_artifact "$d/artifact.json" 17658396706 "$name" 521234170 "$digest" "$expires"; ((++passed))
  for expression in '.id+=1' '.digest="sha256:wrong"' '.size_in_bytes+=1' '.expired=true'                     '.workflow_run.head_sha="176bd3343532804832e19c885643f075ea5bc794"'                     '.workflow_run.id+=1' '.workflow_run.head_repository_id+=1' '.name="different"'; do
    mutate "$d/artifact.json" "$expression"
    reject validate_artifact "$d/mutant" 17658396706 "$name" 521234170 "$digest" "$expires"
  done
  printf 'HISTORICAL_SEAL_METADATA_SELFTEST_PASS %d controls\n' "$passed"
)
if [[ "${1:-}" == --self-test ]]; then
    self_test
    exit
fi

# Validators may be sourced ONLY by the local/hosted pure metadata unit tests.
# This mode never reads tokens, downloads archives or creates runtime files.
if [[ "${1:-}" == --validators-only ]]; then
    [[ "${BASH_SOURCE[0]}" != "$0" ]] || { echo "Source validators for unit tests"; exit 2; }
    return 0
fi

phase=setup
seal_exit()
{
    rc=$?
    if (( rc != 0 )); then
        printf 'HISTORICAL_ARCHIVE_SEAL_FAIL phase=%s rc=%d\n' "$phase" "$rc" >&2
        if [[ -n "${RUNNER_TEMP:-}" && -d "$RUNNER_TEMP/results" ]]; then
            printf 'HISTORICAL_ARCHIVE_SEAL_FAIL phase=%s rc=%d\n' "$phase" "$rc" >"$RUNNER_TEMP/results/seal-status.txt"
            printf 'FAIL: historical archive verification phase=%s rc=%d; guest NOT_RUN\n' "$phase" "$rc" >"$RUNNER_TEMP/results/status.txt"
        fi
    fi
}
trap seal_exit EXIT
work="$RUNNER_TEMP/private68"
install="$RUNNER_TEMP/install68"
mkdir "$work" "$install"
phase=historical-run-api
read_api "$api/actions/runs/$SOURCE_RUN" >"$work/run.json"
phase=historical-run-immutable-identity
validate_run "$work/run.json"
phase=current-pr-api
read_api "$api/pulls/$SOURCE_PR" >"$work/current-pr.json"
phase=current-pr-canonical-identity
validate_current_pr "$work/current-pr.json"
phase=run-pr-association-historical-or-current
validate_association "$work/run.json" "$work/current-pr.json" >"$work/association.json"
cp "$work/association.json" "$RUNNER_TEMP/results/seal-pr-association.json"
cat "$RUNNER_TEMP/results/seal-pr-association.json"
phase=historical-merge-api
read_api "$api/git/commits/$SOURCE_MERGE" >"$work/merge.json"
phase=historical-merge-tree-parents
validate_merge "$work/merge.json"
phase=historical-job-api
read_api "$api/actions/jobs/$SOURCE_JOB" >"$work/job.json"
phase=historical-job-head-steps
validate_job "$work/job.json"

fetch() {
  local id="$1" name="$2" bytes="$3" digest="$4" expires="$5" dest="$6"
  phase="artifact-$id-api"
  read_api "$api/actions/artifacts/$id" >"$dest.json"
  phase="artifact-$id-historical-identity"
  validate_artifact "$dest.json" "$id" "$name" "$bytes" "$digest" "$expires"
  phase="artifact-$id-download"
  timeout --kill-after=5s 120s gh api --hostname github.com "$api/actions/artifacts/$id/zip" >"$dest"
  phase="artifact-$id-byte-size"
  [[ "$(stat -c '%s' "$dest")" == "$bytes" ]]
  phase="artifact-$id-sha256"
  printf '%s  %s\n' "$digest" "$dest" | sha256sum --strict --check --status -
}
phase=boot-zip
fetch 17657603466 "wow64-boot-log-$SOURCE_MERGE-1" 8938 \
  b58c6535f62d7ac6ddcc137ade224b94e031e4ec26261e76626083747e9dca5f \
  2026-12-30T11:41:52Z "$work/boot.zip"
phase=candidate-zip
fetch 17658396706 "wow64-candidate-$SOURCE_MERGE-1" 521234170 \
  98476603b5a6dfbeb38ddcdd24ee3b8b1d7972421b041c2546b9e98eed45decf \
  2026-12-30T11:40:31Z "$work/candidate.zip"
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
                         "tested-SHA256SUMS": 128, "mpeg1-pass.log": 128, "mpeg1-source.log": 512, "mpeg1-pe32.log": 30000, "mpeg1-pe64.log": 30000})
    require(boot.read("mpeg1-pass.log") == b"MPEG1_VERIFIED PE64 PE32\n")
    require(boot.read("mpeg1-source.log") == b"MPEG1_BASE=6412bf8f4074ee229683e0c9d69ae3b42361cbda HEAD=fa2fa9d5d0ebe5c736ab2aa2bce5697ecfe7281c MERGE=4656c10125e51322945ac11eee74bf42f91806e8\n")
    for bits in (32, 64):
        require(boot.read(f"pe{bits}.log").splitlines().count(f"wow64-probe-ok:{bits}".encode()) == 1)
    tested = boot.read("tested-SHA256SUMS")
    match = re.fullmatch(rb"([0-9a-f]{64})  wine-wow64\.tar\.zst\n", tested)
    require(match is not None)
    require(match[1] == b"ae68aec21dbb250d9342203fa31dce4a6e2e6339d96977d21e5ef5b5b30dd026")
    summary = boot.read("boot-step.log").splitlines()
    require(all(summary.count(f"PASS PE{n} (fresh prefix)".encode()) == 1 for n in (32, 64)))

with zipfile.ZipFile(work / "candidate.zip") as candidate:
    check_members(candidate, {"BUILD-INFO.txt": 8192, "SHA256SUMS": 128, name: 600_000_000})
    require(candidate.read("SHA256SUMS") == tested)
    info = candidate.read("BUILD-INFO.txt").decode("utf-8").splitlines()
    for key, expected in {"source_sha": os.environ["SOURCE_MERGE"], "repository": "CaskPort/wine",
                          "source_ref": "refs/pull/68/merge", "run_id": os.environ["SOURCE_RUN"],
                          "run_attempt": "1", "runtime_gate": "not_run",
                          "patch_tree_sha": "ce74dd809a27434f04b3b984e95df94751a2fcdd",
                          "series_sha256": "4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3"}.items():
        require([line for line in info if line.startswith(f"{key}=")] == [f"{key}={expected}"])
    with candidate.open(name) as src, (work / name).open("xb") as dst:
        shutil.copyfileobj(src, dst, 1024 * 1024)
    with (work / name).open("rb") as archive:
        require(hashlib.file_digest(archive, "sha256").hexdigest().encode() == match[1])
    (work / "inner.sha256").write_bytes(match[1] + b"\n")
PY_SEAL

phase=safe-payload-decompress
# Python's data extraction filter rejects escaping links and special files.
timeout --kill-after=5s 70s zstd -dq -o "$work/payload.tar" -- "$work/wine-wow64.tar.zst"
phase=safe-payload-extract
timeout --kill-after=5s 55s python3 - "$work/payload.tar" "$install" <<'PY_TAR'
import sys
import tarfile
with tarfile.open(sys.argv[1], "r:") as tar:
    tar.extractall(path=sys.argv[2], filter="data")
PY_TAR
phase=sealed-runtime-paths
[[ -x "$install/bin/wine" && -x "$install/bin/wineserver" &&
   -s "$install/lib/wine/x86_64-unix/winewayland.so" ]]
[[ $(cat "$work/inner.sha256") == ae68aec21dbb250d9342203fa31dce4a6e2e6339d96977d21e5ef5b5b30dd026 ]]
cp "$work/inner.sha256" "$RUNNER_TEMP/results/"
phase=complete
echo 'HISTORICAL_ARCHIVE_SEAL_PASS' | tee "$RUNNER_TEMP/results/seal-status.txt"
