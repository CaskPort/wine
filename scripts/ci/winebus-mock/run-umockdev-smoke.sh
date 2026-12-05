#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if ! command -v umockdev-run >/dev/null; then
    printf '%s\n' 'UMOCKDEV_BRIDGE status=SKIP missing=umockdev-run'
    exit 77
fi
exec timeout --kill-after=2s 15s umockdev-run --device "$root/fixtures/synthetic-evdev.umockdev" -- python3 "$root/probe-umockdev-enumeration.py"
