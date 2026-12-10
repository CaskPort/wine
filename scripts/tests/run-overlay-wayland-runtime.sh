#!/usr/bin/env bash
# CI-only Issue #22: host XTest -> nested Weston's seat -> native Wine Wayland -> Win32.
# No XWayland server, Wine never gets DISPLAY, and no privileged Weston test module is used.
set -euo pipefail

usage() {
  echo "usage: $0 --wine BIN --out DIR --observer EXE --fixture EXE"
}
WINE='' OUT='' OBS='' FIX=''
while (( $# )); do
  case "$1" in
    --help) usage; exit 0 ;;
    --wine) WINE="$2" ;;
    --out) OUT="$2" ;;
    --observer) OBS="$2" ;;
    --fixture) FIX="$2" ;;
    *) usage >&2; exit 2 ;;
  esac
  shift 2
done
[[ -n "$WINE" && -n "$OUT" && -n "$OBS" && -n "$FIX" ]] || { usage >&2; exit 2; }
mkdir -p "$OUT"
unverified() { echo "UNVERIFIED: $*" >&2; exit 3; }
require() { if ! "$@"; then echo "FAILED: $*" >&2; exit 1; fi; }

# The only X server in this test is the dedicated parent Xvfb started by the workflow.
[[ -n "${DISPLAY:-}" && "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted ]] ||
  unverified "requires isolated Xvfb on a GitHub-hosted Actions runner"
for utility in weston xdotool xwininfo timeout; do
  command -v "$utility" >/dev/null || unverified "missing $utility"
done
XDG_RUNTIME_DIR=$(mktemp -d "$OUT/runtime.XXXXXX")
export XDG_RUNTIME_DIR WAYLAND_DISPLAY=overlay-input-native WINEPREFIX="$OUT/prefix"
export WINEDEBUG=-all WINE_WAYLAND_STEAM_OVERLAY_LAYER=1
export WINEDLLOVERRIDES='mscoree,mshtml='
weston_pid='' obs_pid='' fixture_pid=''
cleanup() {
  local pid
  for pid in "$fixture_pid" "$obs_pid" "$weston_pid"; do
    [[ -z "$pid" ]] || kill "$pid" 2>/dev/null || true
  done
  rm -rf -- "$XDG_RUNTIME_DIR"
}
trap cleanup EXIT

# --no-config prevents ambient XWayland configuration; omit --xwayland (default off).
# Kiosk shell fills the nested output with the sole observer window; coordinates below
# are relative to the Weston host window, not inferred Wine positioning.
width=800 height=600
weston_log="$OUT/weston.log"
window_log="$OUT/weston-window.log"
socket="$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
# Read only the output of the Weston process started by this invocation.
: >"$weston_log"
: >"$window_log"
env -u WAYLAND_DISPLAY -u WAYLAND_SOCKET weston --backend=x11-backend.so --shell=kiosk-shell.so \
  --no-config --socket="$WAYLAND_DISPLAY" --width="$width" --height="$height" --use-pixman \
  --idle-time=0 --log="$weston_log" >"$OUT/weston-stdio.log" 2>&1 &
weston_pid=$!
wid="" window_ready=0
for (( try=0; try<100; try++ )); do
  kill -0 "$weston_pid" 2>/dev/null || unverified "Weston exited (see Weston logs)"
  if [[ -z "$wid" ]]; then
    # Kiosk-shell windows do not promise a Weston-specific title. The X11
    # backend instead logs the output size and the decimal XID it created.
    wid=$(awk -v size="${width}x${height}," '
      $1 ~ /^\[[0-9:.]+\]$/ && $2 == "x11" && $3 == "output" && $4 == size &&
        $5 == "window" && $6 == "id" && $7 ~ /^[1-9][0-9]*$/ && NF == 7 {
          print $7
          exit
        }
    ' "$weston_log")
  fi
  window_ready=0
  if [[ -n "$wid" ]] &&
      LC_ALL=C timeout 1 xwininfo -id "$wid" >"$window_log" 2>&1 &&
      awk -v w="$width" -v h="$height" '
        $1 == "Width:" && $2 == w { width_ok = 1 }
        $1 == "Height:" && $2 == h { height_ok = 1 }
        $1 == "Map" && $2 == "State:" && $3 == "IsViewable" { mapped = 1 }
        END { exit !(width_ok && height_ok && mapped) }
      ' "$window_log"; then
    window_ready=1
  fi
  [[ -S "$socket" && "$window_ready" == 1 ]] && break
  sleep 0.2
done
[[ -S "$socket" ]] || unverified "Weston native Wayland socket not ready (see weston.log)"
[[ -n "$wid" ]] || unverified "Weston did not log an X11 output window id (see weston.log)"
[[ "$window_ready" == 1 ]] ||
  unverified "Weston X11 window $wid is not viewable at ${width}x${height} (see weston-window.log)"
printf 'READY: native Wayland socket and Weston X11 window %s (%sx%s)\n' "$wid" "$width" "$height"
if grep -Eiq 'xwayland.*(loaded|listening|pid)|Loading module.*xwayland' "$OUT/weston.log"; then
  unverified "unexpected Weston XWayland startup"
fi

wine_native() { env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET "$WINE" "$@"; }
export WINEDEBUG=-all
wine_native reg add 'HKCU\Software\Wine\Drivers' /v Graphics /d wayland /f \
  >"$OUT/config.log" 2>&1 || unverified "cannot force the Wine Wayland driver"
wine_native reg query 'HKCU\Software\Wine\Drivers' /v Graphics >>"$OUT/config.log" 2>&1
require grep -Eiq 'Graphics[[:space:]]+REG_SZ[[:space:]]+wayland' "$OUT/config.log"

await_log() {
  local path="$1" pattern="$2" ticks="$3" try
  for (( try=0; try<ticks; try++ )); do
    if [[ -f "$path" ]] && grep -Eq "$pattern" "$path"; then return 0; fi
    sleep 0.2
  done
  return 1
}
start_observer() {
  log="$OUT/$1.log"
  trace="$OUT/$1-wayland.log"
  # Set debug variables only for this client: native driver trace and direct
  # Wayland protocol input are independent evidence from the Win32 observer log.
  export WINEDEBUG=-all,+waylanddrv WAYLAND_DEBUG=client
  timeout -k 5 70 env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET "$WINE" \
    "$OBS" "$log" 50000 >"$trace" 2>&1 &
  obs_pid=$!
  unset WAYLAND_DEBUG
  export WINEDEBUG=-all
  await_log "$log" '^START' 100 || unverified "$1 observer did not map (see native trace)"
  xdotool windowfocus "$wid"
  xdotool mousemove --window "$wid" 170 170
  sleep 0.4
}
inject() {
  xdotool mousemove --window "$wid" 220 210
  sleep 0.2
  xdotool mousemove --window "$wid" 260 250
  sleep 0.2
  xdotool click 1
  xdotool key a
}
# Select event suffix by observer line number, so earlier assertions cannot
# satisfy a later recovery phase. Do not accept clicks/keys that arrived early.
snapshot() { wc -l <"$log"; }
has_event_after() { tail -n "+$(( $1 + 1 ))" "$log" | grep -E "$2" >/dev/null; }
expect_after() {
  for event in 'WM_MOUSEMOVE' 'WM_LBUTTONDOWN' 'WM_LBUTTONUP' \
    'WM_KEYDOWN.*w=0x41' 'WM_KEYUP.*w=0x41'; do
    require has_event_after "$1" "$event"
  done
}
finish_observer() {
  require await_log "$log" '^END' 290
  require wait "$obs_pid"
  obs_pid=""
  # Native Wayland: Wine driver connected to compositor and that client actually
  # received compositor pointer/keyboard messages, even if game input is suppressed.
  require grep -Eq 'waylanddrv:.*wl_display=' "$trace"
  require grep -Eq 'wl_pointer@[0-9]+\.button\(' "$trace"
  require grep -Eq 'wl_keyboard@[0-9]+\.key\(' "$trace"
}
start_fixture() {
  fixture_log="$OUT/$3-fixture.log"
  timeout -k 5 65 env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET FIXTURE_LOG="$fixture_log" \
    "$WINE" "$FIX" "$1" "$2" >"$OUT/$3-fixture-stdio.log" 2>&1 &
  fixture_pid=$!
  require await_log "$fixture_log" "^FIXTURE signaled $1" 110
}
end_fixture() {
  require wait "$fixture_pid"
  fixture_pid=""
  require grep -Eq "$1" "$fixture_log"
}

echo '== S1: baseline native pointer + key delivery =='
export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=3000
start_observer s1
pre=$(snapshot)
inject
sleep 0.8
expect_after "$pre"
finish_observer
echo 'PASS: native Wayland baseline (pointer, clicks, key-down and key-up)'

echo '== S2/NEG: key and click suppression while signaled, then recovery on reset =='
# The held owner plus the large safety cap is the stuck-signaled control.
# Require new protocol pointer/key messages while the owner is still unreset.
# Require *zero* corresponding Win32 click/key events, then show they recover
# with the same injector, observer and build after the normal reset.
export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=3600000
start_observer s2
pre=$(snapshot)
wire_pre=$(wc -l <"$trace")
start_fixture hold 11000 s2
inject
sleep 0.8
kill -0 "$fixture_pid" 2>/dev/null || { echo 'FAILED: control owner exited early'; exit 1; }
if grep -q '^FIXTURE reset' "$fixture_log"; then
  echo 'FAILED: stuck-signaled control reset too early'; exit 1
fi
tail -n "+$(( wire_pre + 1 ))" "$trace" >"$OUT/s2-held-wire.log"
require grep -Eq 'wl_pointer@[0-9]+\.button\(' "$OUT/s2-held-wire.log"
require grep -Eq 'wl_keyboard@[0-9]+\.key\(' "$OUT/s2-held-wire.log"
if has_event_after "$pre" 'WM_(LBUTTONDOWN|LBUTTONUP|KEYDOWN.*w=0x41|KEYUP.*w=0x41)'; then
  echo 'FAILED: input entered the Win32 app while the overlay owner held the event'; exit 1
fi
end_fixture '^FIXTURE reset done'
pre=$(snapshot)
inject
sleep 0.8
expect_after "$pre"
finish_observer
echo 'PASS: stuck-signaled negative control and normal reset recovery'

echo '== S3/S4: abandoned owner, release of pre-held key, then full recovery =='
# Recovery before this long cap makes the owner-liveness path observable.
export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=60000
start_observer s3
inject
sleep 0.3
pre=$(snapshot)
xdotool keydown a
require await_log "$log" '^.*WM_KEYDOWN.*w=0x41' 20
require has_event_after "$pre" 'WM_KEYDOWN.*w=0x41'
start_fixture abandon 2400 s3
end_fixture '^FIXTURE abandoning without reset'
sleep 1
pre=$(snapshot)
xdotool keyup a
sleep 0.8
require has_event_after "$pre" 'WM_KEYUP.*w=0x41'
pre=$(snapshot)
inject
sleep 0.8
expect_after "$pre"
finish_observer
require grep -Eq '^END .*async_A=0x000[01]$' "$log"
echo 'PASS: abandoned-owner recovery and no stuck key'
echo 'PASS: Wine native Wayland runtime regression'
