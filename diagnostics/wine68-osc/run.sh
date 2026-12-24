#!/usr/bin/env bash
set -euo pipefail
root="$1"
results="$2"
[[ "${RUNNER_ENVIRONMENT}" == github-hosted ]]
mkdir -p "$results"
gcc -std=c11 -O2 -Wall -Wextra -Werror osc-probe.c -o osc-native
python3 osc-peer.py 64 ./osc-native | tee "$results/native.json"
for bits in 32 64; do
    if [[ "$bits" == 32 ]]; then
        target=i686-w64-mingw32
        fmt=pei-i386
    else
        target=x86_64-w64-mingw32
        fmt=pei-x86-64
    fi
    "$target-gcc" -std=c11 -Wall -Wextra -Werror -O2 osc-probe.c -o "osc$bits.exe" -lws2_32
    "$target-objdump" -f "osc$bits.exe" | grep -F "file format $fmt" >"$results/pe$bits-format.txt"
done
for bits in 32 64; do
    export WINEPREFIX="$PWD/pfx-$bits" HOME="$PWD/home-$bits"
    mkdir "$HOME"
    export WINELOADER="$root/bin/wine" WINESERVER="$root/bin/wineserver"
    export WINEDLLOVERRIDES="mscoree,mshtml,winemenubuilder.exe=d" WINEDEBUG=-all
    (
        trap 'timeout 10s "$WINESERVER" -k || :' EXIT
        timeout --kill-after=5s 120s "$WINELOADER" wineboot.exe -u >"$results/boot$bits.log" 2>&1
        [[ -d "$WINEPREFIX/drive_c/windows/system32" ]]
        python3 osc-peer.py "$bits" "$WINELOADER" "$PWD/osc$bits.exe" | tee "$results/pe$bits.json"
    )
done
python3 - "$results" <<'PY'
import json,sys
from pathlib import Path
o=Path(sys.argv[1])
for file,bits in [('native.json',64),('pe32.json',32),('pe64.json',64)]:
    rows=json.loads((o/file).read_text())
    assert len(rows)==2 and [(r['bits'],r['negative'],r['rc'],r['result']) for r in rows]==[(bits,False,0,'PASS'),(bits,True,4,'PASS')]
    assert all(r['source_port']!=r['peer_port'] for r in rows)
print('OSC_GATE_PASS')
PY
