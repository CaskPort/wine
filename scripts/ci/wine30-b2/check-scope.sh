#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]]
checkout=$(realpath "$1")
parent=045d9e213e7520e90074bda53693c066314c87dd
[[ "${GITHUB_REPOSITORY:-}" == CaskPort/wine &&
   "${GITHUB_REPOSITORY_ID:-}" == 1389904798 &&
   "${GITHUB_REF:-}" == refs/heads/dot/diag-wine30-b2-pristine &&
   "${GITHUB_EVENT_NAME:-}" == push &&
   "${RUNNER_ENVIRONMENT:-}" == github-hosted &&
   "${GITHUB_RUN_ATTEMPT:-}" == 1 &&
   "$(git -C "$checkout" rev-parse HEAD)" == "$GITHUB_SHA" &&
   "$(git -C "$checkout" show -s --format=%P HEAD)" == "$parent" &&
   "$(git -C "$checkout" rev-parse "$parent^{tree}")" == 00f36b5bc74829f7eaf5a90d15bf1a1ff31aa962 &&
   "$(git -C "$checkout" rev-parse HEAD:scripts/compare-winetest.py)" == 8c8b272c2e48303500b3408e16b20ede2e202fcc ]]
git -C "$checkout" diff --name-status --no-renames "$parent" HEAD | LC_ALL=C sort |
    cmp - <(printf 'A\t%s\n' .github/workflows/b2-pristine.yml \
        docs/verification/winetest-b2-producer.md \
        scripts/ci/wine30-b2/{boot-probe.c,build-pristine.sh,bundle.py,check-scope.sh,deps.sh,fvwm.conf,runtime.py,test-runtime.py,test-verify-attestation.py,verify-attestation.py,xorg.conf} | LC_ALL=C sort)
