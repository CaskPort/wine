#!/usr/bin/env bash
# Invoke with the verified, extracted install used by the boot checks.
set -euo pipefail

[[ $# == 2 ]] || { echo 'usage: smoke-wow64-input.sh INSTALL_ROOT LOG_DIRECTORY' >&2; exit 2; }
install_root=$(realpath -- "$1")
logs=$(realpath -m -- "$2")
here=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
mkdir -p -- "$logs"
temp=$(mktemp -d)
wine="$install_root/bin/wine"
wineserver="$install_root/bin/wineserver"
declare -a children=()
prefix=

cleanup()
{
    if [[ -n $prefix ]]; then
        WINEPREFIX="$prefix" timeout --kill-after=3s 7s "$wineserver" -k || true
    fi
    for pid in "${children[@]}"; do
        [[ -n $pid ]] && kill "$pid" 2>/dev/null || true
    done
    wait || true
    rm -rf -- "$temp"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

wait_for()
{
    local pid=$1 file=$2 marker=$3 seconds=$4 deadline=$((SECONDS + $4))
    while (( SECONDS < deadline )); do
        if tr -d '\r' < "$file" | grep -Fx -- "$marker" > /dev/null; then return; fi
        if ! kill -0 "$pid" 2>/dev/null; then break; fi
        sleep 0.1
    done
    printf 'FAIL: did not observe %s within %s s in %s\n' "$marker" "$seconds" "$file" >&2
    return 1
}

[[ -x $wine && -x $wineserver ]]
x86_64-w64-mingw32-gcc -Werror -Wall -Wextra "$here/wow64-input-probe.c" \
    -o "$temp/input.exe" -luser32
unset WAYLAND_DISPLAY WINEARCH WINEDLLOVERRIDES WINEDLLPATH DISABLE_WINE_WAYLAND_STEAM_OVERLAY_LAYER
export WINELOADER="$wine" WINESERVER="$wineserver" WINEDEBUG=-all,+keyboard
export WINE_WAYLAND_STEAM_OVERLAY_LAYER=1

# Select a free display via Xorg, never a host display. Xorg is runner-local and
# accepts only Unix sockets. The short-lived authority file protects the socket.
auth="$temp/Xauthority"
touch -- "$auth"
chmod 600 -- "$auth"
xauth -f "$auth" add :0 . "$(mcookie)"
export XAUTHORITY="$auth"
"${XORG_BIN:-/usr/lib/xorg/Xorg}" -config "$here/xorg-dummy.conf" -logfile "$logs/Xorg.log" \
    -displayfd 3 -auth "$auth" -nolisten tcp -noreset \
    3>"$temp/display" > "$logs/Xorg.console.log" 2>&1 &
children+=("$!")
deadline=$((SECONDS + 20))
until [[ -s "$temp/display" ]]; do
    (( SECONDS < deadline )) && kill -0 "${children[0]}" 2>/dev/null ||
        { echo 'FAIL: Xorg dummy did not start' >&2; exit 1; }
    sleep 0.1
done
read -r display_number < "$temp/display"
[[ $display_number =~ ^[0-9]+$ ]]
export DISPLAY=":$display_number"
if [[ $display_number != 0 ]]; then
    cookie=$(xauth -f "$auth" list | awk 'NR==1 { print $NF }')
    xauth -f "$auth" add "$DISPLAY" . "$cookie"
fi
timeout --kill-after=2s 8s xdpyinfo | grep -E '^[[:space:]]+XTEST$'
fvwm -f /dev/null > "$logs/fvwm.log" 2>&1 &
children+=("$!")
wm=$!
deadline=$((SECONDS + 10))
until xprop -root _NET_SUPPORTING_WM_CHECK 2>/dev/null | grep -F 'window id #' >/dev/null; do
    (( SECONDS < deadline )) && kill -0 "$wm" 2>/dev/null ||
        { echo 'FAIL: fvwm did not become ready' >&2; exit 1; }
    sleep 0.1
done

start_probe()
{
    local layout=$1
    prefix="$temp/prefix-$layout"
    export WINEPREFIX="$prefix"
    # Isolate first-run graphical dialogs from the input fixture. PE boot is
    # independently checked earlier; this still uses a fresh prefix per layout.
    if ! env -u DISPLAY WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml=" \
        timeout --kill-after=5s 120s "$wine" cmd /d /c ver \
        > "$logs/bootstrap-$layout.log" 2>&1; then
        cat -- "$logs/bootstrap-$layout.log" >&2
        printf 'FAIL: pre-input prefix bootstrap (%s)\n' "$layout" >&2
        return 1
    fi
    timeout --kill-after=3s 10s "$wineserver" -k >> "$logs/bootstrap-$layout.log" 2>&1 || true
    if [[ $layout == jp ]]; then
        setxkbmap -model jp106 -layout jp
    else
        setxkbmap -model pc105 -layout us
    fi
    log="$logs/input-$layout.log"
    driver_log="$logs/driver-$layout.log"
    env WINEDLLOVERRIDES="mscoree,mshtml=" "$wine" "$temp/input.exe" > "$log" 2> "$driver_log" &
    target=$!
    children+=("$target")
    if ! wait_for "$target" "$log" window-ready:1 45; then
        cat -- "$log" >&2
        tail -n 20 "$driver_log" >&2
        return 1
    fi
    windows=$(timeout --kill-after=2s 15s xdotool search --sync --onlyvisible \
        --name '^CaskPort input smoke$')
    window=${windows%%$'\n'*}
    timeout --kill-after=2s 10s xdotool windowfocus --sync "$window"
    xdotool keydown Shift_L keydown 2 keyup 2 keyup Shift_L
    wait_for "$target" "$log" down:50 10
    wait_for "$target" "$log" up:50 10
}

layout_rc=0
start_probe us
wait_for "$target" "$log" char:64 10 || layout_rc=1 # US Shift+2 = at sign
if ! grep -F 'detected layout is "United States keyboard layout' "$driver_log" > /dev/null; then
    echo 'FAIL: US detector result not observed' >&2
    layout_rc=1
fi
if tr -d '\r' < "$log" | grep -Fx char:34 > /dev/null; then layout_rc=1; fi
timeout --kill-after=3s 10s "$wineserver" -k
wait "$target" || true
children[2]=''

start_probe jp
wait_for "$target" "$log" char:34 10 || layout_rc=1 # JP Shift+2 = quotation mark
if ! grep -F 'detected layout is "Japanese 106 keyboard layout"' "$driver_log" > /dev/null; then
    echo 'FAIL: JP detector result not observed' >&2
    layout_rc=1
fi
if tr -d '\r' < "$log" | grep -Fx char:64 > /dev/null; then layout_rc=1; fi
if (( layout_rc == 0 )); then
    printf 'PASS: XTest reaches user32, 2 down/up and US/JP fuzzy detection\n'
fi
if [[ "${CASKPORT_X11_SCENARIO:-all}" == keyboard-only ]]; then
    echo "Overlay not run: dedicated #21 positive control"
    exit "$layout_rc"
fi

"$wine" "$temp/input.exe" --overlay-owner > "$logs/overlay-owner.log" 2>&1 &
owner=$!
children+=("$owner")
wait_for "$owner" "$logs/overlay-owner.log" overlay-ready:1 15
xdotool key b
# Let the Windows queue drain while signaled, then kill the only owner
# without invoking a reset, graceful exit or wineserver shutdown.
sleep 1
kill -KILL "$owner"
wait "$owner" 2>/dev/null || true
children[4]=''
deadline=$((SECONDS + 15))
until tr -d '\r' < "$log" | grep -Fx up:67 > /dev/null; do
    (( SECONDS < deadline )) && kill -0 "$target" 2>/dev/null ||
        { echo 'FAIL: XTest input did not recover after overlay owner died' >&2; exit 1; }
    xdotool key c
    sleep 0.3
done
wait_for "$target" "$log" down:67 5
if tr -d '\r' < "$log" | grep -Ex '(down|up):66' > /dev/null; then
    echo 'FAIL: overlay-active key reached user32; suppression was not exercised' >&2
    exit 1
fi
printf 'PASS: overlay signal suppressed b; c down/up recovered after owner died\n'

exit "$layout_rc"
