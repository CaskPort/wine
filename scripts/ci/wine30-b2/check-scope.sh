#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]]
checkout=$(realpath "$1")
parent=fd50ffa789ae12172ea4cb20c933593d6b99ac04
[[ "${GITHUB_REPOSITORY:-}" == CaskPort/wine &&
   "${GITHUB_REPOSITORY_ID:-}" == 1389904798 &&
   "${GITHUB_REF:-}" == refs/heads/dot/diag-wine30-b2-pristine &&
   "${GITHUB_EVENT_NAME:-}" == push &&
   "${RUNNER_ENVIRONMENT:-}" == github-hosted &&
   "${GITHUB_RUN_ATTEMPT:-}" == 1 &&
   "$(git -C "$checkout" rev-parse HEAD)" == "$GITHUB_SHA" &&
   "$(git -C "$checkout" show -s --format=%P HEAD)" == "$parent" &&
   "$(git -C "$checkout" rev-parse "$parent^{tree}")" == 0da8a3ff890d49f1f2b46dc5174ebb5a838350f1 &&
   "$(git -C "$checkout" rev-parse HEAD:scripts/compare-winetest.py)" == 8c8b272c2e48303500b3408e16b20ede2e202fcc ]]
git -C "$checkout" diff --name-status --no-renames "$parent" HEAD | LC_ALL=C sort |
    cmp - <(printf 'M\t%s\n' .github/workflows/b2-pristine.yml \
        docs/verification/winetest-b2-producer.md \
        scripts/ci/wine30-b2/{bundle.py,check-scope.sh,runtime.py,test-runtime.py} | LC_ALL=C sort)
