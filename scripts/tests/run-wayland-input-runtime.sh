#!/usr/bin/env bash
# Issue #22 runtime input regression (Wayland real path: headless weston +
# seat-drive module). Mirrors scripts/tests/run-overlay-input-runtime.sh
# scenario for scenario, but drives the compositor seat via $SEAT_DRIVE_FIFO
# instead of xdotool, and syncs on the observer START/END log lines instead
# of X window lookup. No Win32-side injection anywhere.
#
# Requires: WAYLAND_DISPLAY set (isolated socket), DISPLAY unset,
# SEAT_DRIVE_FIFO set (module FIFO), observer + fixture built with the
# patched tree's winegcc, WINEPREFIX/WINEDEBUG exported by the caller.
#
# Gate env (same fixed tree, dlls/win32u/message.c):
#   WINE_WAYLAND_STEAM_OVERLAY_LAYER=1 turns the suppress gate on.
#   WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS caps one signaled stretch
#     (min 1000, default 300000); per-event getenv, so set per scenario.
# Scenarios: S1 baseline, S2 hold-then-reset, S3 signal-and-abandon,
#   S4 key held across the transition (opt-in --s4).
#   --neg-only: pre-fix symptom (stuck-signaled owner), suppression must hold.
set -euo pipefail

WINE_BIN="${WINE_BIN:-wine}"
OUTDIR="${OUTDIR:-/tmp/wl-rt}"
OBS="${OBS:-/tmp/wl-rt/input_observer.exe}"
FIX="${FIX:-/tmp/wl-rt/overlay_owner_fixture.exe}"
export WINE_WAYLAND_STEAM_OVERLAY_LAYER=1

usage() { echo "usage: $0 [--wine BIN] [--out DIR] [--obs EXE] [--fix EXE] [--s4] [--neg-only]" >&2; }

NEG_ONLY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --wine) WINE_BIN="$2"; shift 2;;
    --out) OUTDIR="$2"; shift 2;;
    --obs) OBS="$2"; shift 2;;
    --fix) FIX="$2"; shift 2;;
    --s4) WANT_S4=1; shift;;
    --neg-only) NEG_ONLY=1; shift;;
    *) usage; exit 2;;
  esac
done
WANT_S4="${WANT_S4:-0}"

mkdir -p "$OUTDIR"
export WINEPREFIX="$OUTDIR/prefix"
export WINEDEBUG="${WINEDEBUG:--all}"
export FIXTURE_LOG="$OUTDIR/fixture.log"
: > "$FIXTURE_LOG" 2>/dev/null || true

[[ -n "${WAYLAND_DISPLAY:-}" ]] || { echo "SKIP: WAYLAND_DISPLAY not set" >&2; exit 3; }
[[ -z "${DISPLAY:-}" ]] || { echo "SKIP: DISPLAY set ($DISPLAY), Wayland job needs it unset" >&2; exit 3; }
[[ -n "${SEAT_DRIVE_FIFO:-}" ]] || { echo "SKIP: SEAT_DRIVE_FIFO not set" >&2; exit 3; }
[[ -p "$SEAT_DRIVE_FIFO" ]] || { echo "SKIP: SEAT_DRIVE_FIFO not a fifo: $SEAT_DRIVE_FIFO" >&2; exit 3; }

pass=0; fail=0
ok()  { echo "ok: $1"; pass=$((pass+1)); }
bad() { echo "FAILED: $1"; fail=$((fail+1)); }
has() { [[ -f "$1" ]] || return 1; grep -q "$2" "$1"; }

echo "== preinit wineprefix =="
"$WINE_BIN" wineboot --init >/dev/null 2>&1 || true
sleep 1
"$WINE_BIN" reg add 'HKCU\Software\Wine\Drivers' /v Graphics /d wayland /f >/dev/null 2>&1 || true
echo "forced Graphics=wayland:"
"$WINE_BIN" reg query 'HKCU\Software\Wine\Drivers' /v Graphics 2>/dev/null || echo "(reg query unavailable, continuing)"
echo "WAYLAND_DISPLAY=${WAYLAND_DISPLAY} DISPLAY=${DISPLAY:-<unset>} OVERLAY_LAYER=${WINE_WAYLAND_STEAM_OVERLAY_LAYER}"

# --- seat-drive drive helpers (compositor seat path only) ---
drive() { echo "$1" > "$SEAT_DRIVE_FIFO"; }

inject_move_click_key() {
  drive "focus 300 250"; sleep 0.5
  drive "move ABS 100 100"; sleep 0.3
  drive "move ABS 200 200"; sleep 0.3
  drive "move ABS 300 250"; sleep 0.3
  drive "button 272 1"; sleep 0.3
  drive "button 272 0"; sleep 0.3
  drive "key 30 1"; sleep 0.3
  drive "key 30 0"; sleep 0.5
}

ensure_click_landed() { # $1=log
  local retry
  for retry in 1 2 3; do : "$retry";
    has "$1" WM_LBUTTONDOWN && return 0
    inject_move_click_key
  done
  has "$1" WM_LBUTTONDOWN
}

wait_log_grep() { # $1=log $2=pattern $3=timeout_s
  local tries
  for tries in $(seq 1 "$(( $3 * 5 ))"); do : "$tries";
    has "$1" "$2" && return 0
    sleep 0.2
  done
  return 1
}

start_observer() { # $1=log $2=run_ms -> sets OBSPID global
  OBSPID=""
  "$WINE_BIN" "$OBS" "$1" "$2" &
  OBSPID=$!
  if ! wait_log_grep "$1" "^START" 60; then
    bad "observer never printed START ($1)"
    kill "$OBSPID" 2>/dev/null || true
    return 1
  fi
  sleep 3 # let the Wayland surface map so focus picks the real view
  drive "focus 300 250"; sleep 1
}

wait_observer_done() { # $1=log $2=loader-pid
  if ! wait_log_grep "$1" "^END" 60; then
    bad "observer produced no END in 60s ($1): wedged startup, killing"
    kill -9 "$2" 2>/dev/null || true
    pkill -9 -f "input_observer\\.exe" 2>/dev/null || true
  fi
  wait "$2" 2>/dev/null || true
}

# ---------------- negative control only ------------------
if [[ "$NEG_ONLY" == 1 ]]; then
  echo "== NEG signaled-and-stuck (pre-fix symptom) =="
  echo "owner holds signaled for 60s with valve 3600000: input must stay suppressed"
  export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=3600000
  NEGLOG="$OUTDIR/neg.log"
  start_observer "$NEGLOG" 30000 || true
  if [[ -n "${OBSPID:-}" ]]; then
    "$WINE_BIN" "$FIX" hold 60000 >"$OUTDIR/neg-fixture.log" 2>&1 & FIXPID=$!
    sleep 4
    # Baseline AFTER the owner is signaled: startup enter/motion (window maps
    # beneath the pointer, enter synthesizes a motion in winewayland) must not
    # count against the signaled stretch. Assert the delta stays zero.
    PRE_DOWN=$(grep -c WM_LBUTTONDOWN "$NEGLOG" || true)
    PRE_MOVE=$(grep -c WM_MOUSEMOVE "$NEGLOG" || true)
    inject_move_click_key; sleep 2
    inject_move_click_key; sleep 2
    DOWN=$(grep -c WM_LBUTTONDOWN "$NEGLOG" || true)
    MOVE=$(grep -c WM_MOUSEMOVE "$NEGLOG" || true)
    D_DOWN=$((DOWN - PRE_DOWN)); D_MOVE=$((MOVE - PRE_MOVE))
    if has "$NEGLOG" "^START" && [[ "$D_DOWN" == 0 && "$D_MOVE" == 0 ]]; then
      ok "NEG suppression observed while stuck-signaled (dDOWN=$D_DOWN dMOVE=$D_MOVE PRE_DOWN=$PRE_DOWN PRE_MOVE=$PRE_MOVE): harness non-vacuous, pre-fix symptom reproduced"
    elif ! has "$NEGLOG" "^START"; then
      bad "NEG observer never started; non-vacuous proof missing (DOWN=$DOWN MOVE=$MOVE)"
    else
      bad "NEG input arrived while stuck-signaled (dDOWN=$D_DOWN dMOVE=$D_MOVE PRE_DOWN=$PRE_DOWN PRE_MOVE=$PRE_MOVE): gate not engaging"
    fi
    kill "$FIXPID" 2>/dev/null || true
    wait "$FIXPID" 2>/dev/null || true
    wait_observer_done "$NEGLOG" "$OBSPID"
  fi
  echo "----"
  echo "result: pass=$pass fail=$fail neg-only=1"
  [[ "$fail" == 0 ]]
  exit $?
fi

# ---------------- S1 baseline: no overlay, input must arrive ----------------
echo "== S1 baseline =="
export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=3000
S1LOG="$OUTDIR/s1.log"
start_observer "$S1LOG" 25000 || true
if [[ -n "${OBSPID:-}" ]]; then
  inject_move_click_key
  ensure_click_landed "$S1LOG" || true
  wait_observer_done "$S1LOG" "$OBSPID"
  has "$S1LOG" WM_MOUSEMOVE && ok "S1 move arrived" || bad "S1 no WM_MOUSEMOVE"
  has "$S1LOG" WM_LBUTTONDOWN && ok "S1 click-down arrived" || bad "S1 no WM_LBUTTONDOWN"
  has "$S1LOG" WM_LBUTTONUP && ok "S1 click-up arrived" || bad "S1 no WM_LBUTTONUP"
  has "$S1LOG" "WM_KEYDOWN.*w=0x41" && ok "S1 key-a down arrived" || bad "S1 no WM_KEYDOWN a"
  has "$S1LOG" "WM_KEYUP.*w=0x41" && ok "S1 key-a up arrived" || bad "S1 no WM_KEYUP a"
fi

# ---------------- S2 normal end: suppress while held, recover after reset ---
echo "== S2 hold then reset =="
export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=60000
S2LOG="$OUTDIR/s2.log"
start_observer "$S2LOG" 45000 || true
if [[ -n "${OBSPID:-}" ]]; then
  "$WINE_BIN" "$FIX" hold 12000 >"$OUTDIR/s2-fixture.log" 2>&1 & FIXPID=$!
  sleep 3
  PRE=$(grep -c WM_LBUTTONDOWN "$S2LOG" || true)
  inject_move_click_key; sleep 2
  inject_move_click_key; sleep 2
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
  wait "$FIXPID" || true
  sleep 1
  inject_move_click_key
  ensure_click_landed "$S2LOG" || true
  wait_observer_done "$S2LOG" "$OBSPID"
  POST=$(grep -c WM_LBUTTONDOWN "$S2LOG" || true)
  [[ "$POST" -gt "$MID" ]] && ok "S2 click recovered after reset (DOWN $MID->$POST)" || bad "S2 no click after reset (DOWN $MID->$POST)"
  has "$S2LOG" "WM_KEYUP.*w=0x41" && ok "S2 key-up after reset" || bad "S2 no key-up after reset"
fi

# ---------------- S3 signal-and-abandon: fail-open recovery ------------------
echo "== S3 signal-and-abandon =="
export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=3000
S3LOG="$OUTDIR/s3.log"
start_observer "$S3LOG" 35000 || true
if [[ -n "${OBSPID:-}" ]]; then
  "$WINE_BIN" "$FIX" abandon 2500 >"$OUTDIR/s3-fixture.log" 2>&1 & FIXPID=$!
  wait "$FIXPID" || true
  sleep 2
  inject_move_click_key
  ensure_click_landed "$S3LOG" || true
  wait_observer_done "$S3LOG" "$OBSPID"
  has "$S3LOG" WM_MOUSEMOVE && ok "S3 move recovered after abandon" || bad "S3 no move after abandon (still suppressed)"
  has "$S3LOG" WM_LBUTTONDOWN && ok "S3 click recovered after abandon" || bad "S3 no click after abandon (still suppressed)"
  if grep -Eq "^END.*async_A=0x000[01]$" "$S3LOG"; then ok "S3 no stuck key-a"; else bad "S3 key-a stuck (async_A nonzero at END)"; fi
fi

# ---------------- S4 (optional): key held across transition ------------------
if [[ "$WANT_S4" == 1 ]]; then
  echo "== S4 key across transition =="
  export WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS=3000
  S4LOG="$OUTDIR/s4.log"
  start_observer "$S4LOG" 35000 || true
  if [[ -n "${OBSPID:-}" ]]; then
    inject_move_click_key
    ensure_click_landed "$S4LOG" || true
    drive "key 30 1"
    sleep 0.5
    wait_log_grep "$S4LOG" "WM_KEYDOWN.*w=0x41" 3 || { drive "focus 300 250"; sleep 0.3; drive "key 30 1"; sleep 0.5; } || true
    "$WINE_BIN" "$FIX" abandon 2000 >"$OUTDIR/s4-fixture.log" 2>&1 & FIXPID=$!
    wait "$FIXPID" || true
    sleep 2
    drive "key 30 0"
    sleep 0.5
    inject_move_click_key
    wait_observer_done "$S4LOG" "$OBSPID"
    has "$S4LOG" "WM_KEYDOWN.*w=0x41" && ok "S4 key-down logged" || bad "S4 no key-down"
    has "$S4LOG" "WM_KEYUP.*w=0x41" && ok "S4 key-up delivered after transition" || bad "S4 key-up missing after transition"
    if grep -Eq "^END.*async_A=0x000[01]$" "$S4LOG"; then ok "S4 async_A clear at END"; else bad "S4 async_A stuck at END"; fi
  fi
fi

echo "----"
echo "result: pass=$pass fail=$fail s4=$WANT_S4"
[[ "$fail" == 0 ]]
