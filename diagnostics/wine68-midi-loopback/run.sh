#!/usr/bin/env bash
set -euo pipefail
root="$1"
results="$2"
[[ "$RUNNER_ENVIRONMENT" == github-hosted ]]
gcc -std=c11 -Wall -Wextra -Werror -O2 selftest.c -o selftest
./selftest | tee "$results/encoding.txt"
gcc -std=gnu11 -Wall -Wextra -Werror -O2 peer.c -o peer -lasound
for bits in 32 64; do
    if [[ "$bits" == 32 ]]; then
        target=i686-w64-mingw32
        fmt=pei-i386
    else
        target=x86_64-w64-mingw32
        fmt=pei-x86-64
    fi
    "$target-gcc" -std=c11 -Wall -Wextra -Werror -O2 probe.c -o "probe$bits.exe" -lwinmm
    "$target-objdump" -f "probe$bits.exe" | grep -F "file format $fmt" >"$results/pe$bits-format.txt"
done
# Hosted disposable VM only: try its ordinary kernel sequencer module, not a fake device.
if ! [[ -c /dev/snd/seq ]]; then
    if command -v modprobe >/dev/null; then
        sudo -n modprobe snd_seq >"$results/seq-module.txt" 2>&1 || :
        command -v udevadm >/dev/null && udevadm settle --timeout=5 || :
    fi
fi
if ! [[ -c /dev/snd/seq ]]; then
    echo 'UNSUPPORTED_INFRASTRUCTURE: actual ALSA sequencer device unavailable; WinMM runtime NOT_RUN' | tee "$results/status.txt"
    exit 77
fi
set +e
./peer check >"$results/alsa-check.txt" 2>&1
status=$?
set -e
if [[ "$status" == 77 ]]; then
    echo 'UNSUPPORTED_INFRASTRUCTURE: ALSA sequencer cannot open; WinMM runtime NOT_RUN' | tee "$results/status.txt"
    exit 77
fi
test "$status" -eq 0
grep -Fx ALSA_SEQ_AVAILABLE "$results/alsa-check.txt"
python3 -u run.py "$root" "$results" | tee "$results/gate.txt"
grep -Fx MIDI_GATE_PASS "$results/gate.txt"
echo 'PASS: PE32 and PE64, correct controller and intentionally wrong reply controls' >"$results/status.txt"
