#!/usr/bin/env bash
# M1a: archive one staged WOW64 install without rebuilding or publishing it.
set -euo pipefail

if [[ $# != 2 ]]; then
    printf 'usage: %s INSTALL_ROOT OUTPUT_DIRECTORY\n' "$0" >&2
    exit 2
fi

stage=$(realpath -- "$1")
out=$(realpath -m -- "$2")
case "$out/" in
    "$stage/"*) printf 'output must be outside the install tree\n' >&2; exit 2 ;;
esac
[[ ! -e $out && ! -L $out ]] || { printf 'output already exists: %s\n' "$out" >&2; exit 2; }

for file in bin/wine bin/wineserver; do
    [[ -x "$stage/$file" ]] || { printf 'missing executable: %s\n' "$file" >&2; exit 1; }
done
for file in lib/wine/x86_64-unix/ntdll.so \
            lib/wine/i386-windows/kernel32.dll \
            lib/wine/x86_64-windows/kernel32.dll; do
    [[ -s "$stage/$file" ]] || { printf 'missing installed file: %s\n' "$file" >&2; exit 1; }
done

parent=$(dirname -- "$out")
mkdir -p -- "$parent"
tmp=$(mktemp -d -- "$parent/.wow64-package.XXXXXX")
trap 'rm -rf -- "$tmp"' EXIT

archive=wine-wow64.tar.zst
tar --create --zstd --file "$tmp/$archive" --directory "$stage" .
(
    cd -- "$tmp"
    sha256sum -- "$archive" > SHA256SUMS
    sha256sum --check --strict SHA256SUMS
)
{
    printf 'source_sha=%s\n' "${GITHUB_SHA:-local}"
    printf 'source_ref=%s\n' "${GITHUB_REF:-local}"
    printf 'repository=%s\n' "${GITHUB_REPOSITORY:-local}"
    printf 'workflow=%s\n' "${GITHUB_WORKFLOW_REF:-local}"
    printf 'run_id=%s\n' "${GITHUB_RUN_ID:-local}"
    printf 'run_attempt=%s\n' "${GITHUB_RUN_ATTEMPT:-local}"
    printf 'patch_tree_sha=%s\n' "${PATCH_TREE_SHA:-unknown}"
    printf 'series_sha256=%s\n' "${SERIES_SHA256:-unknown}"
    printf 'runtime_gate=not_run\n'
} > "$tmp/BUILD-INFO.txt"
mv --no-target-directory -- "$tmp" "$out"
