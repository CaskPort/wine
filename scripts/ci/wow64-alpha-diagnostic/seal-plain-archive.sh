#!/usr/bin/env bash
# Archived-only source/boot admission; no Wine command, fallback, or release.
set -euo pipefail
phase=scope
sealed=no
trap 'rc=$?; if (( rc != 0 )) && [[ $sealed == no ]]; then
    printf "PLAIN_ARCHIVE_UNVERIFIED phase=%s\n" "$phase"; exit 2
fi' EXIT
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted &&
   ${GITHUB_REPOSITORY:-} == CaskPort/wine && ${GITHUB_REPOSITORY_ID:-} == 1389904798 &&
   ${GITHUB_EVENT_NAME:-} == pull_request && ${GITHUB_HEAD_REF:-} == dot/wow64-alpha-diagnostic &&
   ${GITHUB_BASE_REF:-} == develop && ${GITHUB_RUN_ATTEMPT:-} == 1 && -n ${GH_TOKEN:-} ]]
root=$(realpath -- "${RUNNER_TEMP:?}")
work="$root/alpha-archive-private"
notes="$root/alpha-logs"
install="$root/alpha-install"
[[ ! -e $work && ! -L $work && ! -e $notes && ! -L $notes && ! -e $install && ! -L $install ]]
mkdir -m 700 "$work" "$notes"
api=repos/CaskPort/wine/actions
run=48449327430
job=148821146881
head=0a337266eab4f0e8a10897b9e338d68cafc3a9c1
merge=d2e847c11ee9ff96227039878e657c772cdbdff1
candidate=16358861828
boot=16357544574
candidate_sha=a0778120841cdd03c91869d33e9a6cd1c744aac78b0e2f6b8af42a35976f6c34
boot_sha=05c592874842103ad8ce83abe65efc0acfdc6d6b72f9ed6707f04663ba0fe0e8
inner=1a1c112278e2220ae690c593d565116d45ebe47820bac3c813af48c4ceb85dfb

phase=archive-run
timeout --kill-after=3s 25s gh api "$api/runs/$run" >"$work/run.json"
jq -e --argjson run "$run" --arg head "$head" '
    .id == $run and .head_sha == $head and .head_branch == "fix/crypt32-use-upstream-ncrypt-defines" and .run_attempt == 1 and
    .repository.id == 1389904798 and .head_repository.id == 1389904798 and
    .event == "pull_request" and .path == ".github/workflows/build.yml" and
    .status == "completed" and .conclusion == "success"
' "$work/run.json" >/dev/null

phase=archive-build-and-boot
timeout --kill-after=3s 25s gh api "$api/jobs/$job" >"$work/job.json"
jq -e --argjson job "$job" --argjson run "$run" '
    def ok($step):
        [.steps[] | select(.name == $step and .status == "completed" and .conclusion == "success")]
        | length == 1;
    .id == $job and .run_id == $run and .run_attempt == 1 and
    .head_sha == "0a337266eab4f0e8a10897b9e338d68cafc3a9c1" and
    .name == "WOW64 build (i386,x86_64)" and .status == "completed" and .conclusion == "success" and
    ok("Build") and ok("Package WOW64 candidate (M1a, not a release)") and
    ok("Upload unverified WOW64 candidate") and
    ok("Download the exact candidate from this workflow") and
    ok("Smoke PE32 and PE64 in fresh prefixes (M1b, boot only)") and ok("Upload WOW64 boot evidence")
' "$work/job.json" >/dev/null

fetch() {
    local id=$1 name=$2 digest=$3 expires=$4 target=$5 expected_size=$6 size
    timeout --kill-after=3s 25s gh api "$api/artifacts/$id" >"$target.json"
    size=$(jq -er --argjson id "$id" --argjson run "$run" --arg head "$head" --arg name "$name" \
        --arg digest "sha256:$digest" --arg expires "$expires" --argjson expected_size "$expected_size" '
        select(.id == $id and .name == $name and .digest == $digest and
               .size_in_bytes == $expected_size and
               .expired == false and .expires_at == $expires and
               ((.expires_at | fromdateiso8601) > now + 15*60) and
               .workflow_run.id == $run and .workflow_run.repository_id == 1389904798 and
               .workflow_run.head_repository_id == 1389904798 and .workflow_run.head_sha == $head and
               .workflow_run.head_branch == "fix/crypt32-use-upstream-ncrypt-defines")
        | .size_in_bytes' "$target.json")
    # Fixed authenticated REST endpoint only. No metadata-supplied URL.
    timeout --kill-after=5s 95s gh api "$api/artifacts/$id/zip" >"$target"
    [[ $(stat -c '%s' "$target") == "$size" ]]
    printf '%s  %s\n' "$digest" "$target" | sha256sum --check --strict --status -
}

phase=boot-zip
fetch "$boot" "wow64-boot-log-$merge-1" "$boot_sha" "2026-12-17T02:23:56Z" "$work/boot.zip" 867
expected=$'boot-step.log\npe32.log\npe64.log\ntested-SHA256SUMS'
[[ $(unzip -Z1 "$work/boot.zip" | LC_ALL=C sort) == "$expected" ]]
unzip -p "$work/boot.zip" tested-SHA256SUMS >"$work/tested-SHA256SUMS"
cmp -s "$work/tested-SHA256SUMS" <(printf '%s  wine-wow64.tar.zst\n' "$inner")
unzip -p "$work/boot.zip" boot-step.log >"$work/boot-summary.raw"
for pe in 32 64; do
    [[ $(grep -Fxc "PASS PE$pe (fresh prefix)" "$work/boot-summary.raw") == 1 ]]
done

phase=candidate-zip
fetch "$candidate" "wow64-candidate-$merge-1" "$candidate_sha" "2026-12-17T02:22:42Z" "$work/candidate.zip" 521137013
expected=$'BUILD-INFO.txt\nSHA256SUMS\nwine-wow64.tar.zst'
[[ $(unzip -Z1 "$work/candidate.zip" | LC_ALL=C sort) == "$expected" ]]
for f in BUILD-INFO.txt SHA256SUMS wine-wow64.tar.zst; do
    unzip -p "$work/candidate.zip" "$f" >"$work/$f"
done
rm -f "$work/candidate.zip"
phase=candidate-source
for row in "source_sha=$merge" "repository=CaskPort/wine" "run_id=$run" "run_attempt=1"; do
    [[ $(grep -Fxc -- "$row" "$work/BUILD-INFO.txt") == 1 ]]
done
cmp -s "$work/SHA256SUMS" "$work/tested-SHA256SUMS"
(cd "$work" && sha256sum --check --strict --status SHA256SUMS)
mkdir -m 700 "$install"
tar --extract --zstd --no-same-owner --no-same-permissions --file "$work/wine-wow64.tar.zst" --directory "$install"
[[ -x "$install/bin/wine" && -x "$install/bin/wineserver" ]]
[[ -s "$install/lib/wine/x86_64-unix/winewayland.so" ]]
cp -- "$work/BUILD-INFO.txt" "$work/SHA256SUMS" "$notes/"
printf '%s\n' "run=$run" "head=$head" "artifact=$candidate" "digest=sha256:$candidate_sha" \
    >"$notes/verified-artifact.txt"
printf '%s\n' "source_run=$run" "source_merge=$merge" "candidate_artifact=$candidate" \
    "boot_artifact=$boot" "boot_zip_sha256=$boot_sha" "tested_sha256=$inner" 'PE32=PASS' 'PE64=PASS' \
    >"$notes/verified-boot.txt"
rm -rf -- "$work"
sealed=yes
printf 'PLAIN_ARCHIVE_VERIFIED source=%s archive_sha256=%s boot=PE32_AND_PE64\n' "$merge" "$inner"
