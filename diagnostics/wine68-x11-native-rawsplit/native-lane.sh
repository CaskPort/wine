#!/bin/bash
set -euo pipefail
[[ $# == 2 && "$RUNNER_ENVIRONMENT" == github-hosted ]]
here=$(dirname "$(realpath "${BASH_SOURCE[0]}")")
config=$(realpath "$1"); lane=$(realpath -m "$2")
[[ ! -e "$lane" ]]; mkdir -m 700 "$lane"
unset DISPLAY WAYLAND_DISPLAY WAYLAND_SOCKET
auth="$lane/Xauthority"; touch "$auth"; chmod 600 "$auth"
xauth -f "$auth" add :0 . "$(mcookie)"
export XAUTHORITY="$auth"
 /usr/lib/xorg/Xorg -config "$config" -logfile "$lane/Xorg.log" \
  -displayfd 3 -auth "$auth" -nolisten tcp -noreset \
  3>"$lane/display" >"$lane/Xorg.console.log" 2>&1 &
pid=$!
cleanup(){ kill "$pid" 2>/dev/null || true; wait "$pid" || true; rm -f -- "$auth"; }
trap cleanup EXIT
deadline=$((SECONDS+20))
until [[ -s "$lane/display" ]]; do
  (( SECONDS < deadline )) && kill -0 "$pid" 2>/dev/null || { echo XORG_SETUP_FAIL; exit 2; }
  sleep .1
done
read -r d < "$lane/display"; [[ "$d" =~ ^[0-9]+$ ]]
export DISPLAY=":$d"
if [[ "$d" != 0 ]]; then
  cookie=$(xauth -f "$auth" list | awk 'NR==1 { print $NF }')
  xauth -f "$auth" add "$DISPLAY" . "$cookie"
fi
timeout 8s xdpyinfo | grep -E '^[[:space:]]+XTEST$'
timeout --kill-after=5s 60s python3 -u "$here/native_protocol.py" | tee "$lane/protocol.log"
grep -Fx NATIVE_XI2_CORE_PROTOCOL_PASS "$lane/protocol.log"
