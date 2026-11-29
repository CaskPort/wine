#!/usr/bin/env bash
# Diagnostic probe for #25 / #48 (diagnostic only, not a product test).
# Verifies, on a #48-applied WoW64 build, that the synthetic Steam virtual
# controller (vid 0x28de / pid 0x11ff, devnode /dev/input/event0) reaches the
# winebus startup-scan filter and branches by PROTON_NO_STEAMINPUT:
# detected when unset, ignored only when =1. A normal pad
# (/dev/input/event1) must reach the defer branch in both conditions
# (negative control).
# Scope: this is a startup-scan filter control only. The TRACE lines fire
# before evdev creation, so they are NOT enumeration-completion logs, and
# post-startup hotplug is a separate result.
# Usage: run-steaminput-probe.sh <install-root> <logs-dir>
set -euo pipefail
install=$1
logs=$2
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
fixture="$root/fixtures/steam-virtual.umockdev"
mkdir -p "$logs"
# Prefixes live in a temp dir outside $logs: a Wine prefix's dosdevices
# holds symlinks to the host side, so it must never be part of the
# uploaded evidence.
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

if ! command -v umockdev-run >/dev/null; then
    echo 'STEAMINPUT_PROBE status=SKIP missing=umockdev-run'
    exit 77
fi

# The packaged tree is $STAGE/usr at the tar root, so wine lives in bin/.
wine="$install/bin/wine"
server="$install/bin/wineserver"
[[ -x $wine && -x $server ]] || {
    echo "STEAMINPUT_PROBE status=SETUP_FAIL reason=wine binaries missing under $install/bin"
    exit 1
}

# 0. Fixture pre-check: both event nodes visible via libudev with the
# PRODUCT lines winebus uses to fill desc.vid/desc.pid.
umockdev-run --device "$fixture" -- python3 "$root/probe-steaminput-fixture.py" 2>&1 | tee "$logs/fixture-precheck.log"
grep -Fx 'STEAMINPUT_FIXTURE status=PASS steam=1 pad=1' "$logs/fixture-precheck.log" >/dev/null

run_one() {
    local tag=$1
    shift
    local prefix="$work/prefix-$tag"
    # bus_udev.c / main.c use WINE_DEFAULT_DEBUG_CHANNEL(hid), so the
    # detected/ignoring/deferring TRACE lines need +hid (+winebus enables
    # a channel these files never use). 124 = the 90s timeout fired.
    local rc=0
    timeout --kill-after=10s 90s env -u DISPLAY \
        WINEDEBUG=+hid WINEDLLOVERRIDES='mscoree,mshtml=' WINEPREFIX="$prefix" "$@" \
        umockdev-run --device "$fixture" -- \
        "$wine" cmd /d /c ver >"$logs/wine-$tag.log" 2>&1 || rc=$?
    echo "wine cmd exit code (124 = timeout): $rc" >> "$logs/wine-$tag.log"
    echo "$rc" > "$logs/wine-$tag.exit"
    WINEPREFIX="$prefix" timeout --kill-after=5s 30s "$server" -k >/dev/null 2>&1 || true
}

run_one unset env -u PROTON_NO_STEAMINPUT
run_one set env PROTON_NO_STEAMINPUT=1

count() { grep -c -F "$1" "$2" || true; }
# Each TRACE line carries its devnode, so tie every verdict to the fixture node.
# debugstr_a(devnode) wraps the node in double quotes, so the real lines
# are evdev "/dev/input/event0": detected ... -- an unquoted pattern
# matches nothing, even on a success log (dot, #49 comment 7255856992).
detected_unset=$(count 'evdev "/dev/input/event0": detected steam input virtual controller' "$logs/wine-unset.log")
ignoring_unset=$(count 'evdev "/dev/input/event0": ignoring steam input virtual controller' "$logs/wine-unset.log")
deferring_unset=$(count 'evdev "/dev/input/event1": deferring' "$logs/wine-unset.log")
detected_set=$(count 'evdev "/dev/input/event0": detected steam input virtual controller' "$logs/wine-set.log")
ignoring_set=$(count 'evdev "/dev/input/event0": ignoring steam input virtual controller' "$logs/wine-set.log")
deferring_set=$(count 'evdev "/dev/input/event1": deferring' "$logs/wine-set.log")
hid_unset=$(count 'trace:hid' "$logs/wine-unset.log")
hid_set=$(count 'trace:hid' "$logs/wine-set.log")
rc_unset=$(cat "$logs/wine-unset.exit")
rc_set=$(cat "$logs/wine-set.exit")

printf 'unset: detected(event0)=%s ignoring(event0)=%s deferring(event1)=%s hid_lines=%s wine_exit=%s\n' \
    "$detected_unset" "$ignoring_unset" "$deferring_unset" "$hid_unset" "$rc_unset"
printf 'set:   detected(event0)=%s ignoring(event0)=%s deferring(event1)=%s hid_lines=%s wine_exit=%s\n' \
    "$detected_set" "$ignoring_set" "$deferring_set" "$hid_set" "$rc_set"
grep -h -F -e 'detected steam input virtual controller' -e 'ignoring steam input virtual controller' -e 'deferring' \
    "$logs/wine-unset.log" "$logs/wine-set.log" | sort | uniq -c | tee "$logs/verdict-lines.log" || true

# A Wine run that did not complete, or produced no hid-channel output at
# all, is a setup failure, not a verdict about the filter.
if (( rc_unset != 0 || rc_set != 0 )); then
    echo "STEAMINPUT_PROBE status=SETUP_FAIL reason=wine cmd exited non-zero (unset=$rc_unset set=$rc_set)"
    exit 1
fi
if (( hid_unset == 0 || hid_set == 0 )); then
    echo 'STEAMINPUT_PROBE status=SETUP_FAIL reason=wine produced no hid-channel output'
    exit 1
fi

ok=1
(( detected_unset >= 1 )) || { echo 'FAIL: unset run did not detect the Steam virtual controller (event0)'; ok=0; }
(( ignoring_unset == 0 )) || { echo 'FAIL: unset run ignored the Steam virtual controller (event0)'; ok=0; }
(( ignoring_set >= 1 )) || { echo 'FAIL: =1 run did not ignore the Steam virtual controller (event0)'; ok=0; }
(( detected_set == 0 )) || { echo 'FAIL: =1 run still detected the Steam virtual controller (event0)'; ok=0; }
(( deferring_unset >= 1 )) || { echo 'FAIL: normal pad was not deferred in the unset run (event1)'; ok=0; }
(( deferring_set >= 1 )) || { echo 'FAIL: normal pad was not deferred in the =1 run (event1)'; ok=0; }

if (( ok )); then
    echo 'STEAMINPUT_PROBE status=PASS scope=startup-scan-filter-control unset=detected(event0) set=ignored(event0) defer_both=1(event1)'
    echo 'Scope note: this proves the startup-scan filter branches by setting; it is NOT enumeration completion, and post-startup hotplug is a separate result.'
    exit 0
fi
echo 'STEAMINPUT_PROBE status=FAIL (see counts above; filter did not branch as expected)'
exit 1
