#!/bin/bash
set -euo pipefail
[[ $RUNNER_ENVIRONMENT == github-hosted ]]
export PATH=/usr/bin:/bin LC_ALL=C
export WINEPREFIX="$PWD/pfx" HOME="$PWD/home"
mkdir "$HOME"
export WINEDLLOVERRIDES="winemenubuilder.exe,mscoree,mshtml=d"
export WINESERVER="$1/bin/wineserver" WINELOADER="$1/bin/wine"
trap 'timeout 8s "$WINESERVER" -k || :' EXIT

phase()
{
    local name=$1 rc=0
    shift
    printf '%s\tbegin\n' "$name" >>results/startup.tsv
    "$@" || rc=$?
    printf '%s\texit\t%d\n' "$name" "$rc" >>results/startup.tsv
    return "$rc"
}

# Use the same prefix setup as the successful MPEG-1 control: the loader starts wineserver.
WINEDEBUG=-all phase wineboot timeout --kill-after=5s 90s "$WINELOADER" wineboot.exe -u
export WINEDEBUG=-all,+dmo,+loaddll
phase matrix python3 -u phase-variants.py
