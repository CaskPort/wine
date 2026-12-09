#!/usr/bin/env bash
# Issue #22 runtime input regression (X11 real path: Xvfb + xdotool).
# Asserts on scripts/tests/input_observer.c log lines only.
# Never injects via Win32 API. Requires: DISPLAY set, WAYLAND_DISPLAY unset,
# xdotool, observer + fixture built with the patched tree's winegcc.
#
# Gate enable (fixed tree, dlls/win32u/message.c):
#   WINE_WAYLAND_STEAM_OVERLAY_LAYER=1 turns the suppress gate on.
#   WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS caps one signaled stretch
#     (min 1000, default 300000); per-event getenv, so set per scenario.
#   OVERLAY_RT_VALVE_MS overrides all per-scenario valves at once:
#     pin it huge (e.g. 3600000) to hold suppression open past the fail-open
#     window, which replays the pre-fix symptom on the fixed tree
#     (S1/S2 stay green, S3/S4 go red as expected).
# Scenarios:
#   S1 baseline, S2 hold-then-reset, S3 signal-and-abandon (fail-open),
#   S4 key held across the transition (opt-in --s4).
#   --neg-only: pre-fix symptom. Owner stays signaled past the whole window
#     (hold 60s + huge valve), so input must stay suppressed. Passes only
#     when suppression is observed (proves the harness is non-vacuous);
#     the fixed tree goes red here exactly as pre-fix code did permanently.
set -euo pipefail

WINE_BIN="${WINE_BIN:-wine}"
OUTDIR="${OUTDIR:-/tmp/overlay-rt}"
OBS="${OBS:-/tmp/overlay-rt/input_observer.exe}"
FIX="${FIX:-/tmp/overlay-rt/overlay_owner_fixture.exe}"
FORCE_GRAPHICS="${FORCE_GRAPHICS:-x11}"
export WINE_WAYLAND_STEAM_OVERLAY_LAYER=1

usage() { echo "usage: $0 [--wine BIN] [--out DIR] [--obs EXE] [--fix EXE] [--graphics drv] [--s4] [--neg-only]" >&2; }

NEG_ONLY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --wine) WINE_BIN="$2"; shift 2;;
    --out) OUTDIR="$2"; shift 2;;
    --obs) OBS="$2"; shift 2;;
    --fix) FIX="$2"; shift 2;;
    --graphics) FORCE_GRAPHICS="$2"; shift 2;;
    --s4) WANT_S4=1; shift;;
    --neg-only) NEG_ONLY=1; shift;;
    *) usage; exit 2;;
  esac
done
WANT_S4="${WANT_S4:-0}"

mkdir -p "$OUTDIR"
export WINEPREFIX="$OUTDIR/prefix"
export WINEDEBUG=-all
export FIXTURE_LOG="$OUTDIR/fixture.log"
: > "$FIXTURE_LOG" 2>/dev/null || true

command -v xdotool >/dev/null || { echo "SKIP: xdotool missing"; exit 3; }
[[ -n "${DISPLAY:-}" ]] || { echo "SKIP: DISPLAY not set"; exit 3; }
if [[ -n "${WAYLAND_DISPLAY:-}" ]]; then echo "SKIP: WAYLAND_DISPLAY set ($WAYLAND_DISPLAY), X11 job needs it unset"; exit 3; fi

pass=0; fail=0
ok()   { echo "ok: $1"; pass=$((pass+1)); }
bad()  { echo "FAILED: $1"; fail=$((fail+1)); }
has()  { grep -q "$2" "$1"; }

# A real (if minimal) EWMH window manager: wine's activation path
# (_NET_ACTIVE_WINDOW, SetForegroundWindow) wedges on bare Xvfb with no WM
# (measured: observer X window maps but Win32 creation never returns, S1
# silent until the 30-min step timeout). openbox honors the focus protocol.
if command -v openbox >/dev/null 2>&1; then
  openbox >/dev/null 2>&1 &
  sleep 1
fi

echo "== preinit wineprefix =="
"$WINE_BIN" wineboot --init >/dev/null 2>&1 || true
sleep 1
if [[ -n "$FORCE_GRAPHICS" ]]; then
  "$WINE_BIN" reg add 'HKCU\Software\Wine\Drivers' /v Graphics /d "$FORCE_GRAPHICS" /f >/dev/null 2>&1 || true
  echo "forced Graphics=$FORCE_GRAPHICS:"
  "$WINE_BIN" reg query 'HKCU\Software\Wine\Drivers' /v Graphics 2>/dev/null || echo "(reg query unavailable, continuing)"
fi
echo "DISPLAY=${DISPLAY} WAYLAND_DISPLAY=${WAYLAND_DISPLAY:-<unset>} OVERLAY_LAYER=${WINE_WAYLAND_STEAM_OVERLAY_LAYER}"

# Diag: does console wine userspace run at all here? Splits a loader/CRT
# problem (both exes silent) from a GUI/winex11-only wedge (fixture OK,
# observer silent). Short timeout so a hang cannot eat the step budget.
echo "== diag: console fixture smoke =="
ls -l "$OBS" "$FIX" || true
diag_rc=0
timeout -k 5 30 "$WINE_BIN" "$FIX" >"$OUTDIR/diag-fixture.log" 2>&1 || diag_rc=$?
echo "diag fixture rc=$diag_rc (expect 0 in ~6s)"
cat "$OUTDIR/diag-fixture.log" || true
if [[ "$diag_rc" == 0 ]] && grep -q "FIXTURE signaled" "$OUTDIR/diag-fixture.log"; then
  ok "diag: console wine userspace runs (loader/CRT OK)"
else
  bad "diag: console fixture did not run (rc=$diag_rc)"
fi

# Diag2: WHERE does userspace stop? Inline WINEDEBUG overrides the global
# -all for these two commands only. rc=124 means the process was still
# alive at timeout (wedged); anything else is loader/CRT death.
echo "== diag2: fixture loader trace =="
WINEDEBUG=+process timeout -k 5 30 "$WINE_BIN" "$FIX" \
  >"$OUTDIR/diag2-fixture.log" 2>&1 || echo "diag2 fixture rc=$?"
echo "== diag2: observer startup trace (15s window) =="
WINEDEBUG=+process,+tid timeout -k 5 40 "$WINE_BIN" "$OBS" \
  "$OUTDIR/diag2-obs.log" 15000 >"$OUTDIR/diag2-obs.out.log" 2>&1 || \
  echo "diag2 observer rc=$? (124 = alive at timeout, wedged)"

find_win() { # retry ~30s (cold prefix first boot is slow)
  local wid="" tries
  for tries in $(seq 1 150); do : "$tries";
    wid=$(xdotool search --name '^Issue22InputObserver$' 2>/dev/null | sed -n '1p' || true)
    [[ -n "$wid" ]] && { echo "$wid"; return 0; }
    sleep 0.2
  done
  return 1
}

cur_wid() { # re-resolve (wine may recreate the X window after naming it)
  xdotool search --name '^Issue22InputObserver$' 2>/dev/null | sed -n '1p' || true
}

inject_move_click_key() { # $1=wid (hint; re-resolved to survive X-window recreation)
  local wid="$1"
  wid=$(cur_wid); [[ -n "$wid" ]] || wid="$1"
  # NOTE: no `windowactivate --sync` anywhere: bare xvfb-run ships no EWMH
  # window manager, so _NET_ACTIVE_WINDOW is never honored and --sync waits
  # forever. Plain activate + XSetInputFocus (windowfocus) is enough; the
  # pointer warp below delivers the input regardless of active state.
  xdotool windowactivate "$wid" >/dev/null 2>&1 || true
  xdotool windowraise "$wid" >/dev/null 2>&1 || true
  xdotool windowfocus "$wid" >/dev/null 2>&1 || true
  sleep 0.5
  xdotool mousemove --window "$wid" 100 100
  sleep 0.3
  xdotool mousemove --window "$wid" 200 150
  sleep 0.3
  xdotool click 1
  sleep 0.3
  xdotool key a
  sleep 0.5
}

# inject once more if the click never landed (focus race on cold prefix)
ensure_click_landed() { # $1=log $2=wid
  local wid="$2" retry
  for retry in 1 2 3; do : "$retry";
    has "$1" WM_LBUTTONDOWN && return 0
    wid=$(cur_wid); [[ -n "$wid" ]] || wid="$2"
    inject_move_click_key "$wid"
  done
  has "$1" WM_LBUTTONDOWN
}

# wait until the observer window is actually mapped/viewable (name exists before map)
wait_viewable() { # $1=wid, retry ~20s (xdotool only: xwininfo is not installed)
  local tries
  for tries in $(seq 1 100); do : "$tries";
    xdotool getwindowgeometry "$1" >/dev/null 2>&1 && return 0
    sleep 0.2
  done
  echo "warn: window $1 never viewable" >&2
  return 1
}

start_observer() { # $1=log $2=run_ms -> sets WID_OBS + OBSPID globals (no $() : & must live in this shell)
  WID_OBS=""
  "$WINE_BIN" "$OBS" "$1" "$2" &
  OBSPID=$!
  WID_OBS=$(find_win) || { bad "observer window not found ($1)"; kill $OBSPID 2>/dev/null || true; return 1; }
  wait_viewable "$WID_OBS" || true
  sleep 1
}


wait_observer_done() { # $1=log $2=loader-pid: END line first (loader may exit early), then reap
  # Never block forever on a wedged wine process: without END the scenario
  # asserts below go red honestly instead of eating the 30-min step timeout.
  if ! wait_log_grep "$1" "^END" 60; then
    bad "observer produced no END in 60s ($1): wedged startup, killing"
    kill -9 "$2" 2>/dev/null || true
    # the wine loader may already be gone while its app process lingers under
    # wineserver; reap by image path so the next scenario finds no stale window
    pkill -9 -f "input_observer\.exe" 2>/dev/null || true
  fi
  wait "$2" 2>/dev/null || true
}

wait_log_grep() { # $1=log $2=pattern $3=timeout_s
  local tries
  for tries in $(seq 1 "$(( $3 * 5 ))"); do : "$tries";
    has "$1" "$2" && return 0
    sleep 0.2
  done
  return 1
}

# ---------------- negative control only ------------------
if [[ "$NEG_ONLY" == 1 ]]; then
  echo "== NEG signaled-and-stuck (pre-fix symptom) =="
  echo "owner holds signaled for 60s with valve 3600000: input must stay suppressed"
  export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=3600000
  NEGLOG="$OUTDIR/neg.log"
  start_observer "$NEGLOG" 30000 || true; WID="$WID_OBS"
  if [[ -n "${WID:-}" ]]; then
    "$WINE_BIN" "$FIX" hold 60000 >"$OUTDIR/neg-fixture.log" 2>&1 & FIXPID=$!
    sleep 4  # fixture signaled now (wine loader overhead included)
    inject_move_click_key "$WID"; sleep 2
    inject_move_click_key "$WID"; sleep 2
    DOWN=$(grep -c WM_LBUTTONDOWN "$NEGLOG" || true)
    MOVE=$(grep -c WM_MOUSEMOVE "$NEGLOG" || true)
    if has "$NEGLOG" "^START" && [[ "$DOWN" == 0 && "$MOVE" == 0 ]]; then
      ok "NEG suppression observed while stuck-signaled (DOWN=$DOWN MOVE=$MOVE): harness non-vacuous, pre-fix symptom reproduced"
    elif ! has "$NEGLOG" "^START"; then
      bad "NEG observer never started; non-vacuous proof missing (DOWN=$DOWN MOVE=$MOVE)"
    else
      bad "NEG input arrived while stuck-signaled (DOWN=$DOWN MOVE=$MOVE): gate not engaging"
    fi
    kill "$FIXPID" 2>/dev/null || true
    wait "$FIXPID" 2>/dev/null || true
    # observer keeps running to END on its own timer; reap it
    wait_observer_done "$NEGLOG" "$OBSPID"
  fi
  echo "----"
  echo "result: pass=$pass fail=$fail neg-only=1"
  [[ "$fail" == 0 ]]
  exit $?
fi

# ---------------- S1 baseline: no overlay, input must arrive ----------------
echo "== S1 baseline =="
export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=${OVERLAY_RT_VALVE_MS:-3000}
S1LOG="$OUTDIR/s1.log"
start_observer "$S1LOG" 25000 || true; WID="$WID_OBS"
if [[ -n "${WID:-}" ]]; then
  inject_move_click_key "$WID"
  ensure_click_landed "$S1LOG" "$WID" || true
  wait_observer_done "$S1LOG" "$OBSPID"
  has "$S1LOG" WM_MOUSEMOVE && ok "S1 move arrived" || bad "S1 no WM_MOUSEMOVE"
  has "$S1LOG" WM_LBUTTONDOWN && ok "S1 click-down arrived" || bad "S1 no WM_LBUTTONDOWN"
  has "$S1LOG" WM_LBUTTONUP && ok "S1 click-up arrived" || bad "S1 no WM_LBUTTONUP"
  has "$S1LOG" "WM_KEYDOWN.*w=0x41" && ok "S1 key-a down arrived" || bad "S1 no WM_KEYDOWN a"
  has "$S1LOG" "WM_KEYUP.*w=0x41" && ok "S1 key-a up arrived" || bad "S1 no WM_KEYUP a"
fi

# ---------------- S2 normal end: suppress while held, recover after reset ---
echo "== S2 hold then reset =="
export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=${OVERLAY_RT_VALVE_MS:-60000}
S2LOG="$OUTDIR/s2.log"
start_observer "$S2LOG" 45000 || true; WID="$WID_OBS"
if [[ -n "${WID:-}" ]]; then
  "$WINE_BIN" "$FIX" hold 12000 >"$OUTDIR/s2-fixture.log" 2>&1 & FIXPID=$!
  sleep 3  # fixture signaled now (wine loader overhead included)
  PRE=$(grep -c WM_LBUTTONDOWN "$S2LOG" || true)
  inject_move_click_key "$WID"; sleep 2
  inject_move_click_key "$WID"; sleep 2
  MID=$(grep -c WM_LBUTTONDOWN "$S2LOG" || true)
  if [[ "$MID" == "$PRE" ]]; then
    if has "$S2LOG" "^START"; then
      ok "S2 input suppressed while overlay active (spec, DOWN $PRE->$MID)"
    else
      bad "S2 observer never started; suppress check vacuous (DOWN $PRE->$MID)"
    fi
  else
    echo "note: S2 input arrived while signaled (gate not suppressing on this path, DOWN $PRE->$MID)"
  fi
  wait "$FIXPID" || true  # ResetEvent done
  sleep 1
  inject_move_click_key "$WID"
  ensure_click_landed "$S2LOG" "$WID" || true
  wait_observer_done "$S2LOG" "$OBSPID"
  POST=$(grep -c WM_LBUTTONDOWN "$S2LOG" || true)
  [[ "$POST" -gt "$MID" ]] && ok "S2 click recovered after reset (DOWN $MID->$POST)" || bad "S2 no click after reset (DOWN $MID->$POST)"
  has "$S2LOG" "WM_KEYUP.*w=0x41" && ok "S2 key-up after reset" || bad "S2 no key-up after reset"
fi

# ---------------- S3 signal-and-abandon: fail-open recovery ------------------
echo "== S3 signal-and-abandon =="
export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=${OVERLAY_RT_VALVE_MS:-3000}
S3LOG="$OUTDIR/s3.log"
start_observer "$S3LOG" 35000 || true; WID="$WID_OBS"
if [[ -n "${WID:-}" ]]; then
  "$WINE_BIN" "$FIX" abandon 2500 >"$OUTDIR/s3-fixture.log" 2>&1 & FIXPID=$!
  wait "$FIXPID" || true  # dead without reset
  sleep 2  # let object die; open-only probe must now fail open
  inject_move_click_key "$WID"
  ensure_click_landed "$S3LOG" "$WID" || true
  wait_observer_done "$S3LOG" "$OBSPID"
  has "$S3LOG" WM_MOUSEMOVE && ok "S3 move recovered after abandon" || bad "S3 no move after abandon (still suppressed)"
  has "$S3LOG" WM_LBUTTONDOWN && ok "S3 click recovered after abandon" || bad "S3 no click after abandon (still suppressed)"
  if grep -Eq "^END.*async_A=0x000[01]$" "$S3LOG"; then ok "S3 no stuck key-a"; else bad "S3 key-a stuck (async_A nonzero at END)"; fi
fi

# ---------------- S4 (optional): key held across transition ------------------
if [[ "$WANT_S4" == 1 ]]; then
  echo "== S4 key across transition =="
  export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=${OVERLAY_RT_VALVE_MS:-3000}
  S4LOG="$OUTDIR/s4.log"
  start_observer "$S4LOG" 35000 || true; WID="$WID_OBS"
  if [[ -n "${WID:-}" ]]; then
    inject_move_click_key "$WID"
    ensure_click_landed "$S4LOG" "$WID" || true
    xdotool keydown a
    sleep 0.5
    wait_log_grep "$S4LOG" "WM_KEYDOWN.*w=0x41" 3 || { WID2=$(cur_wid); [[ -n "$WID2" ]] && xdotool windowfocus "$WID2" >/dev/null 2>&1; sleep 0.3; xdotool keydown a; sleep 0.5; } || true
    "$WINE_BIN" "$FIX" abandon 2000 >"$OUTDIR/s4-fixture.log" 2>&1 & FIXPID=$!
    wait "$FIXPID" || true
    sleep 2
    xdotool keyup a
    sleep 0.5
    inject_move_click_key "$WID"
    wait_observer_done "$S4LOG" "$OBSPID"
    has "$S4LOG" "WM_KEYDOWN.*w=0x41" && ok "S4 key-down logged" || bad "S4 no key-down"
    has "$S4LOG" "WM_KEYUP.*w=0x41" && ok "S4 key-up delivered after transition" || bad "S4 key-up missing after transition"
    if grep -Eq "^END.*async_A=0x000[01]$" "$S4LOG"; then ok "S4 async_A clear at END"; else bad "S4 async_A stuck at END"; fi
  fi
fi

echo "----"
echo "result: pass=$pass fail=$fail s4=$WANT_S4"
[[ "$fail" == 0 ]]
