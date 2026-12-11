#!/usr/bin/env bash
# Retrieve one sealed #58 candidate on GitHub-hosted infrastructure only.
set -euo pipefail
phase=arguments
unverified() { printf 'RTSP_HOST_UNVERIFIED: phase=%s reason=%s\n' "$phase" "$1" >&2; exit 2; }
trap 'unverified "sealed archive validation failed"' ERR
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted &&
   ${GITHUB_REPOSITORY:-} == CaskPort/wine && $# == 1 ]] ||
    unverified 'same-repository GitHub-hosted invocation required'
[[ -n "${RUNNER_TEMP:-}" && "$1" == "$RUNNER_TEMP/rtsp58-replay" && ! -e "$1" ]] ||
    unverified 'expected unused diagnostic directory'
[[ -n "${GH_TOKEN:-}" ]] || unverified 'same-repository Actions reader token unavailable'
out=$1
mkdir -m 700 "$out"
base=repos/CaskPort/wine/actions
run=48705775256
job=149716436163
id=16485783269
repo=1389904798
head=e1d87b49df9a7e0b14248d355d238ef7842f8c14
merge=89543fd75a405f9803e87556d17ec920609e62e7
patches=857c3d3bf07df01619495a976549bccccdcd12e3
digest=97ef3f38b5ff8d9986719cfdf12bff67f0ecc65d72e295f4b2b719ff819212d0
inner=bac824f5c70c78953765e2494936a1510bfbab0f14a92992da3093a71ce5bbe7
name=wow64-candidate-$merge-1
command -v gh >/dev/null && command -v jq >/dev/null || unverified 'runner API prerequisites missing'

phase=archive-source-run
gh api "$base/runs/$run" >"$out/run.json"
jq -e --argjson run "$run" --argjson repo "$repo" --arg head "$head" '
    .id == $run and .repository.id == $repo and .head_repository.id == $repo and
    .event == "pull_request" and .run_attempt == 1 and .head_sha == $head and
    .head_branch == "test/rtsp-live-mediaengine" and .path == ".github/workflows/build.yml" and
    .status == "completed" and .conclusion == "failure"
' "$out/run.json" >/dev/null || unverified 'sealed run ancestry or workflow did not match'
phase=archive-source-job
gh api "$base/jobs/$job" >"$out/job.json"
jq -e --argjson job "$job" --argjson run "$run" '
    def one($name; $result):
      [.steps[] | select(.name == $name and .status == "completed" and .conclusion == $result)]
      | length == 1;
    .id == $job and .run_id == $run and .name == "WOW64 build (i386,x86_64)" and
    .status == "completed" and .conclusion == "failure" and
    one("Build";"success") and
    one("Package WOW64 candidate (M1a, not a release)";"success") and
    one("Upload unverified WOW64 candidate";"success") and
    one("Download the exact candidate from this workflow";"success") and
    one("Smoke PE32 and PE64 in fresh prefixes (M1b, boot only)";"success") and
    one("Upload WOW64 boot evidence";"success") and
    one("Verify synthetic RTSP live playback from this build (draft only)";"failure")
' "$out/job.json" >/dev/null || unverified 'archived build or boot was not proven'
phase=archive-metadata
gh api "$base/artifacts/$id" >"$out/artifact.json"
jq -e --argjson id "$id" --argjson run "$run" --argjson repo "$repo" --arg head "$head" \
    --arg name "$name" --arg digest "sha256:$digest" '
    .id == $id and .name == $name and .digest == $digest and .size_in_bytes == 521194902 and
    .expired == false and .expires_at == "2026-12-18T04:18:06Z" and
    ((.expires_at | fromdateiso8601) > now + 15*60) and
    .workflow_run.id == $run and .workflow_run.repository_id == $repo and
    .workflow_run.head_repository_id == $repo and .workflow_run.head_sha == $head and
    .workflow_run.head_branch == "test/rtsp-live-mediaengine"
' "$out/artifact.json" >/dev/null || unverified 'candidate identity or remaining lifetime did not match'
phase=archive-download
# No URL from metadata is followed; the REST endpoint is fixed.
timeout --kill-after=5s 100s gh api "$base/artifacts/$id/zip" >"$out/sealed.zip"
printf '%s  %s\n' "$digest" "$out/sealed.zip" | sha256sum --check --strict >/dev/null
expected=$(printf '%s\n' BUILD-INFO.txt SHA256SUMS wine-wow64.tar.zst)
members=$(unzip -Z1 "$out/sealed.zip" | LC_ALL=C sort)
[[ "$members" == "$expected" ]] || unverified 'candidate ZIP members differ'
for file in BUILD-INFO.txt SHA256SUMS wine-wow64.tar.zst; do
    unzip -p "$out/sealed.zip" "$file" >"$out/$file"
done
rm -- "$out/sealed.zip"
phase=archive-seal
for line in "source_sha=$merge" 'repository=CaskPort/wine' "run_id=$run" 'run_attempt=1' \
    "patch_tree_sha=$patches"; do
    [[ $(grep -Fxc -- "$line" "$out/BUILD-INFO.txt") == 1 ]] ||
        unverified 'internal build provenance did not match'
done
[[ $(cat "$out/SHA256SUMS") == "$inner  wine-wow64.tar.zst" &&
   $(wc -l <"$out/SHA256SUMS") == 1 ]] || unverified 'inner seal differs from boot evidence'
(cd "$out" && sha256sum --check --strict SHA256SUMS >/dev/null)
printf 'RTSP_ARCHIVE_SEAL run=%s artifact=%s merge=%s sha256=%s\n' "$run" "$id" "$merge" "$inner"
