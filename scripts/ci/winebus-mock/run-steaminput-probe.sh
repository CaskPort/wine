#!/usr/bin/env bash
# Diagnostic probe for #25 / #48 (diagnostic only, not a product test).
# Verifies, on a #48-applied WoW64 build, that the synthetic Steam virtual
# controller (vid 0x28de / pid 0x11ff, devnode present) is enumerated by
# winebus when PROTON_NO_STEAMINPUT is unset, and excluded only when =1.
# A normal pad must be deferred in both conditions (negative control).
# Usage: run-steaminput-probe.sh <install-root> <logs-dir>
set -euo pipefail
install=$1
logs=$2
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
fixture="$root/fixtures/steam-virtual.umockdev"
mkdir -p "$logs"

if ! command -v umockdev-run >/dev/null; then
    echo 'STEAMINPUT_PROBE status=SKIP missing=umockdev-run'
    exit 77
fi

# 0. Fixture pre-check: both event nodes visible via libudev with the
# PRODUCT lines winebus uses to fill desc.vid/desc.pid.
umockdev-run --device "$fixture" -- python3 "$root/probe-steaminput-fixture.py" 2>&1 | tee "$logs/fixture-precheck.log"
grep -Fx 'STEAMINPUT_FIXTURE status=PASS steam=1 pad=1' "$logs/fixture-precheck.log" >/dev/null

run_one() {
    local tag=$1
    shift
    local prefix="$logs/prefix-$tag"
    timeout --kill-after=10s 90s env -u DISPLAY \
        WINEDEBUG=+winebus WINEDLLOVERRIDES='mscoree,mshtml=' WINEPREFIX="$prefix" "$@" \
        umockdev-run --device "$fixture" -- \
        "$install/usr/bin/wine" cmd /d /c ver >"$logs/wine-$tag.log" 2>&1 || true
    WINEPREFIX="$prefix" timeout --kill-after=5s 30s "$install/usr/bin/wineserver" -k >/dev/null 2>&1 || true
}

run_one unset env -u PROTON_NO_STEAMINPUT
run_one set env PROTON_NO_STEAMINPUT=1

count() { grep -c -F "$1" "$2" || true; }
detected_unset=$(count 'detected steam input virtual controller' "$logs/wine-unset.log")
ignoring_unset=$(count 'ignoring steam input virtual controller' "$logs/wine-unset.log")
deferring_unset=$(count 'deferring' "$logs/wine-unset.log")
detected_set=$(count 'detected steam input virtual controller' "$logs/wine-set.log")
ignoring_set=$(count 'ignoring steam input virtual controller' "$logs/wine-set.log")
deferring_set=$(count 'deferring' "$logs/wine-set.log")

printf 'unset: detected=%s ignoring=%s deferring=%s\n' "$detected_unset" "$ignoring_unset" "$deferring_unset"
printf 'set:   detected=%s ignoring=%s deferring=%s\n' "$detected_set" "$ignoring_set" "$deferring_set"
grep -h -F -e 'detected steam input virtual controller' -e 'ignoring steam input virtual controller' -e 'deferring' \
    "$logs/wine-unset.log" "$logs/wine-set.log" | sort | uniq -c | tee "$logs/verdict-lines.log" || true

ok=1
(( detected_unset >= 1 )) || { echo 'FAIL: unset run did not detect the Steam virtual controller'; ok=0; }
(( ignoring_unset == 0 )) || { echo 'FAIL: unset run ignored the Steam virtual controller'; ok=0; }
(( ignoring_set >= 1 )) || { echo 'FAIL: =1 run did not ignore the Steam virtual controller'; ok=0; }
(( detected_set == 0 )) || { echo 'FAIL: =1 run still detected the Steam virtual controller'; ok=0; }
(( deferring_unset >= 1 )) || { echo 'FAIL: normal pad was not deferred in the unset run'; ok=0; }
(( deferring_set >= 1 )) || { echo 'FAIL: normal pad was not deferred in the =1 run'; ok=0; }

if (( ok )); then
    echo 'STEAMINPUT_PROBE status=PASS unset=detected set=ignored defer_both=1'
    exit 0
fi
echo 'STEAMINPUT_PROBE status=FAIL (see counts above; Wine enumeration was not proven)'
exit 1
