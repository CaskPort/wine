#!/bin/bash
set -euo pipefail
[[ $RUNNER_ENVIRONMENT == github-hosted ]]
export PATH=/usr/bin:/bin LC_ALL=C
export WINEPREFIX="$PWD/pfx" HOME="$PWD/home"
mkdir "$HOME"
export WINEDLLOVERRIDES="winemenubuilder.exe,mscoree,mshtml=d"
export WINESERVER="$1/bin/wineserver" WINELOADER="$1/bin/wine"
trap 'timeout 8s "$WINESERVER" -k || :' EXIT
WINEDEBUG=-all timeout --kill-after=5s 90s "$WINELOADER" wineboot.exe -u
"$WINESERVER" -p
export WINEDEBUG=-all,+dmo,+loaddll
python3 -u batch.py
