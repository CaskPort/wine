#!/usr/bin/env bash
# Run only against a trusted same-run CI artifact, not an arbitrary archive.
set -euo pipefail

if [[ $# != 2 ]]; then
    printf 'usage: %s ARTIFACT_DIRECTORY LOG_DIRECTORY\n' "$0" >&2
    exit 2
fi

artifact=$(realpath -- "$1")
logs=$(realpath -m -- "$2")
here=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

# Accept exactly the one expected entry; sha256sum must never read arbitrary paths.
archive=wine-wow64.tar.zst
mapfile -t sums < "$artifact/SHA256SUMS"
if [[ ${#sums[@]} != 1 || ! ${sums[0]} =~ ^[[:xdigit:]]{64}\ \ wine-wow64\.tar\.zst$ ]]; then
    printf 'unexpected SHA256SUMS format\n' >&2
    exit 1
fi
(
    cd -- "$artifact"
    sha256sum --check --strict SHA256SUMS
)
mkdir -- "$work/install"
tar --extract --zstd --no-same-owner --no-same-permissions \
    --file "$artifact/$archive" --directory "$work/install"
wine="$work/install/bin/wine"
server="$work/install/bin/wineserver"
[[ -x $wine && -x $server ]]
mkdir -p -- "$logs"
printf '%s\n' "${sums[0]}" > "$logs/tested-SHA256SUMS"

i686-w64-mingw32-gcc -Werror -Wall -Wextra -DEXPECTED_BITS=32 \
    "$here/wow64-boot-probe.c" -o "$work/pe32.exe"
x86_64-w64-mingw32-gcc -Werror -Wall -Wextra -DEXPECTED_BITS=64 \
    "$here/wow64-boot-probe.c" -o "$work/pe64.exe"

unset WINEARCH WINEDLLOVERRIDES WINEDLLPATH WINELOADER WINESERVER
export WINEDEBUG=-all WINELOADER="$wine" WINESERVER="$server"
for bits in 32 64; do
    export WINEPREFIX="$work/prefix-pe$bits"
    # The probe is the first command ever run with this prefix.
    rc=0
    timeout --kill-after=5s 120s "$wine" "$work/pe$bits.exe" \
        > "$logs/pe$bits.log" 2>&1 || rc=$?
    timeout --kill-after=5s 10s "$server" -k >> "$logs/pe$bits.log" 2>&1 || true
    if (( rc != 0 )); then
        cat -- "$logs/pe$bits.log" >&2
        printf 'FAIL PE%s, exit=%s\n' "$bits" "$rc" >&2
        exit 1
    fi
    if [[ ! -d $WINEPREFIX/drive_c/windows/system32 ]] ||
       ! tr -d '\r' < "$logs/pe$bits.log" | grep -Fx "wow64-probe-ok:$bits" > /dev/null; then
        printf 'FAIL PE%s: fresh prefix or probe success marker missing\n' "$bits" >&2
        exit 1
    fi
    printf 'PASS PE%s (fresh prefix)\n' "$bits"
done

# Draft-only regression. Reuse this exact verified install before cleanup.
if [[ ${GITHUB_HEAD_REF:-} == dot/wine59-mpeg1-parser-eos ]]; then
    bash "$here/mpeg1/run.sh" "$work/install" "$logs" "$artifact"
    grep -Fx 'MPEG1_VERIFIED PE64 PE32' "$logs/mpeg1-pass.log"
fi
