#!/bin/bash
set -euo pipefail
[[ $# == 5 && "$RUNNER_ENVIRONMENT" == github-hosted ]]
here=$(dirname "$(realpath "${BASH_SOURCE[0]}")")
install=$(realpath "$1"); exe=$(realpath "$2"); lane=$(realpath -m "$3"); abi=$4; mode=$5
[[ ! -e "$lane" ]]; mkdir -m 700 "$lane"
declare -a children=()
cleanup() {
  for pid in "${children[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
unset DISPLAY WAYLAND_DISPLAY WAYLAND_SOCKET
auth="$lane/Xauthority"; touch "$auth"; chmod 600 "$auth"
xauth -f "$auth" add :0 . "$(mcookie)"
export XAUTHORITY="$auth"
# Exact Xorg dummy/fvwm setup from #42, different private display per lane.
 /usr/lib/xorg/Xorg -config "$here/xorg-dummy.conf" -logfile "$lane/Xorg.log" \
   -displayfd 3 -auth "$auth" -nolisten tcp -noreset \
   3>"$lane/display" >"$lane/Xorg.console.log" 2>&1 &
children+=("$!")
deadline=$((SECONDS+20))
until [[ -s "$lane/display" ]]; do
  (( SECONDS < deadline )) && kill -0 "${children[0]}" 2>/dev/null || { echo XORG_SETUP_FAIL; exit 2; }
  sleep .1
done
read -r d < "$lane/display"; [[ "$d" =~ ^[0-9]+$ ]]
export DISPLAY=":$d"
if [[ "$d" != 0 ]]; then
  cookie=$(xauth -f "$auth" list | awk 'NR==1 { print $NF }')
  xauth -f "$auth" add "$DISPLAY" . "$cookie"
fi
timeout 8s xdpyinfo | grep -E '^[[:space:]]+XTEST$'
# FVWM defaults to MouseFocus; explicitly preserve focus until a real click.
if [[ ${WINE68_ACTIVATION_PROBE:-0} == 1 ]]; then
  printf '%s\n' 'Style * ClickToFocus, ClickToFocusPassesClick' > "$lane/fvwm-activation.conf"
  config="$lane/fvwm-activation.conf"
else
  config=/dev/null
fi
fvwm -f "$config" > "$lane/fvwm.log" 2>&1 &
children+=("$!")
deadline=$((SECONDS+10))
until xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -F 'window id #' >/dev/null; do
  (( SECONDS < deadline )) && kill -0 "${children[1]}" 2>/dev/null || { echo FVWM_SETUP_FAIL; exit 3; }
  sleep .1
done
printf 'XORG_DUMMY_READY %s\n' "$DISPLAY"
timeout --kill-after=10s 300s python3 -u "$here/run.py" "$install" "$exe" "$lane/probe" "$abi" "$mode"
