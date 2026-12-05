#!/usr/bin/env bash
set -euo pipefail
install=$1 exe=$2 sampler=$3 logs=$4
mkdir -p "$logs"
export WINEPREFIX="$logs/prefix"
unset WAYLAND_DISPLAY WINEDLLOVERRIDES WINEARCH WINEDLLPATH WINELOADER WINESERVER
unset WINE_LAYERED_OVERLAY_ALPHA WINE_LAYERED_OVERLAY_SHAPE
unset PROTON_LAYERED_OVERLAY_ALPHA PROTON_LAYERED_OVERLAY_SHAPE
export WINEDEBUG=-all,+loaddll
xcompmgr -n >"$logs/compositor.log" 2>&1 &
compositor=$!
"$sampler" backdrop >"$logs/backdrop.log" 2>&1 &
backdrop=$!
target=0
cleanup() {
    timeout --kill-after=2s 10s "$install/bin/wineserver" -k >/dev/null 2>&1 || true
    for pid in "$target" "$backdrop" "$compositor"; do
        if ((pid)); then kill "$pid" 2>/dev/null || true; fi
    done
    rm -rf -- "$WINEPREFIX"
}
trap cleanup EXIT
capture=
for _ in $(seq 1 30); do
    kill -0 "$compositor" "$backdrop"
    for candidate in overlay root; do
        if CASK_CAPTURE="$candidate" "$sampler" preflight >"$logs/preflight-$candidate.log" 2>&1; then
            capture=$candidate
            break 2
        fi
    done
    sleep 0.2
done
if [[ -z $capture ]]; then echo COMPOSITOR_PREFLIGHT_FAILED; exit 2; fi
echo "capture=$capture"
env -u DISPLAY WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml=' timeout --kill-after=5s 90s \
    "$install/bin/wine" cmd /d /c ver >"$logs/bootstrap.log" 2>&1
"$install/bin/wine" "$exe" >"$logs/win32.log" 2>"$logs/wine.log" &
target=$!
# Windows stdout uses CRLF; normalize the evidence copy for assertions.
for _ in $(seq 1 100); do
    if grep -qx visible <(tr -d '\r' <"$logs/win32.log"); then break; fi
    if ! kill -0 "$target"; then break; fi
    sleep 0.2
done
grep -E '^ulw=1 .*bits=32$' <(tr -d '\r' <"$logs/win32.log") && grep -qx visible <(tr -d '\r' <"$logs/win32.log") ||
    { echo WIN32_API_OR_VISIBILITY_FAILED; exit 2; }
grep -Eiq '(winex11\.drv|winex11.so)' "$logs/wine.log" || { echo X11_BACKEND_UNVERIFIED; exit 2; }
xwininfo -root -tree >"$logs/x11-tree.log"
xid=$(awk '/"Cask alpha fixture"/ {print $1;exit}' "$logs/x11-tree.log")
[[ $xid =~ ^0x[0-9a-f]+$ ]] || { echo X11_WINDOW_UNVERIFIED; exit 2; }
xwininfo -id "$xid" >"$logs/x11-visual.log"
grep -Eq 'Depth: 32$' "$logs/x11-visual.log" || { echo X11_ARGB_VISUAL_UNVERIFIED; exit 2; }
rc=2
for try in $(seq 1 12); do
    rc=0
    CASK_CAPTURE="$capture" "$sampler" verify >"$logs/pixels-$try.log" 2>&1 || rc=$?
    if ((rc==0)); then break; fi
    sleep 0.25
done
cat "$logs/pixels-$try.log"
case "$rc" in
  0) echo PER_PIXEL_ALPHA_PASS ;;
  1) echo COMPOSITED_PIXELS_MISMATCH ;;
  *) echo COMPOSITED_CAPTURE_UNVERIFIED ;;
esac
exit "$rc"
