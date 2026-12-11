#!/usr/bin/env bash
# Verify the same workflow run's checkout, artifact and completed boot seal.
set -euo pipefail
phase=arguments
finished=no
unverified() { finished=yes; printf 'RTSP_RUNTIME_UNVERIFIED phase=%s reason=%s\n' "$phase" "$1"; exit 2; }
trap 'rc=$?; if (( rc != 0 )) && [[ $finished == no ]]; then
    printf "RTSP_RUNTIME_UNVERIFIED phase=%s reason=unexpected-exit\n" "$phase"; exit 2
fi' EXIT
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted &&
   ${GITHUB_REPOSITORY:-} == CaskPort/wine && ${GITHUB_EVENT_NAME:-} == pull_request &&
   ${RUNNER_ARCH:-} == X64 && ${RUNNER_OS:-} == Linux &&
   ${GITHUB_RUN_ATTEMPT:-} == 1 && $# == 3 ]] || unverified runner-scope
root=$(realpath -- "${RUNNER_TEMP:?}")
artifact=$(realpath -- "$1")
work=$(realpath -- "$2")
boot_sha=$3
[[ $artifact == "$root/wow64-rtsp-artifact" && $work == "$root/rtsp-runtime."* &&
   -O $work && ! -e $work/install && "$boot_sha" =~ ^[a-f0-9]{64}$ ]] ||
   unverified argument-or-digest

phase=checkout
head_sha=$(git rev-parse HEAD)
patch_tree=$(git rev-parse HEAD:patches)
series=$(git show HEAD:patches/series.conf | sha256sum | cut -d ' ' -f 1)
[[ "$head_sha" == "$GITHUB_SHA" ]] || unverified source-head
# Actions expression comparisons ignore case; enforce the literal prefix here,
# before hashing or unpacking the artifact, and bind it to checkout context.
[[ "${GITHUB_HEAD_REF:-}" == test/rtsp-?* && "${GITHUB_BASE_REF:-}" == develop ]] ||
    unverified draft-opt-in
jq -e --arg repo "$GITHUB_REPOSITORY" --arg head "$GITHUB_HEAD_REF" '
    .pull_request | .draft == true and .base.ref == "develop" and
    .head.repo.full_name == $repo and .head.ref == $head
' "$GITHUB_EVENT_PATH" >/dev/null || unverified draft-opt-in
pr_head=$(jq -er '.pull_request.head.sha' "$GITHUB_EVENT_PATH")
pr_base=$(jq -er '.pull_request.base.sha' "$GITHUB_EVENT_PATH")
parents=$(git cat-file commit HEAD | awk 'NF == 0 {exit} $1 == "parent" {print $2}')
[[ "$pr_head" =~ ^[a-f0-9]{40}$ && "$pr_base" =~ ^[a-f0-9]{40}$ &&
   "$parents" == "$pr_base"$'\n'"$pr_head" ]] || unverified merge-parents

phase=seal
expected=$'BUILD-INFO.txt\nSHA256SUMS\nwine-wow64.tar.zst'
[[ $(find "$artifact" -mindepth 1 -maxdepth 1 -printf '%f\n' | LC_ALL=C sort) == "$expected" ]] ||
    unverified archive-members
for f in BUILD-INFO.txt SHA256SUMS wine-wow64.tar.zst; do
    [[ -f "$artifact/$f" && ! -L "$artifact/$f" ]] || unverified archive-file-type
done
meta="$artifact/BUILD-INFO.txt"
[[ $(stat -c '%s' "$meta") -le 4096 && $(stat -c '%s' "$artifact/SHA256SUMS") -le 128 ]] ||
    unverified oversized-metadata
for row in "source_sha=$GITHUB_SHA" "source_ref=$GITHUB_REF" "repository=$GITHUB_REPOSITORY" \
    "workflow=$GITHUB_WORKFLOW_REF" "run_id=$GITHUB_RUN_ID" 'run_attempt=1' \
    "patch_tree_sha=$patch_tree" "series_sha256=$series" 'runtime_gate=not_run'; do
    [[ $(grep -Fxc -- "$row" "$meta") == 1 ]] || unverified mismatched-metadata
done
mapfile -t sums <"$artifact/SHA256SUMS"
[[ ${#sums[@]} == 1 && "${sums[0]}" == "$boot_sha  wine-wow64.tar.zst" ]] ||
    unverified boot-seal-mismatch
(cd -- "$artifact" && sha256sum --check --strict --status SHA256SUMS) ||
    unverified archive-digest
mkdir "$work/install"
tar --extract --zstd --no-same-owner --no-same-permissions \
    --file "$artifact/wine-wow64.tar.zst" --directory "$work/install" ||
    unverified extraction
[[ -x "$work/install/bin/wine" && -x "$work/install/bin/wineserver" ]] ||
    unverified installed-tools
finished=yes
printf 'RTSP_RUNTIME_SEAL source=%s sha256=%s\n' "$GITHUB_SHA" "$boot_sha"
