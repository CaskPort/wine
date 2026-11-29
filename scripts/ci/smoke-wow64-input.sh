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
    local layout=$1 label=${2:-$1}
    prefix="$temp/prefix-$label"
    export WINEPREFIX="$prefix"
    # Isolate first-run graphical dialogs from the input fixture. PE boot is
    # independently checked earlier; this still uses a fresh prefix per layout.
    if ! env -u DISPLAY WINEDEBUG=-all WINEDLLOVERRIDES="mscoree,mshtml=" \
        timeout --kill-after=5s 120s "$wine" cmd /d /c ver \
        > "$logs/bootstrap-$label.log" 2>&1; then
        cat -- "$logs/bootstrap-$label.log" >&2
        printf 'FAIL: pre-input prefix bootstrap (%s)\n' "$layout" >&2
        return 1
    fi
    timeout --kill-after=3s 10s "$wineserver" -k >> "$logs/bootstrap-$label.log" 2>&1 || true
    if [[ $layout == jp ]]; then
        setxkbmap -model jp106 -layout jp || return 1
    else
        setxkbmap -model pc105 -layout us || return 1
    fi
    log="$logs/input-$label.log"
    driver_log="$logs/driver-$label.log"
    env WINEDLLOVERRIDES="mscoree,mshtml=" "$wine" "$temp/input.exe" > "$log" 2> "$driver_log" &
    target=$!
    children+=("$target")
    if ! wait_for "$target" "$log" window-ready:1 45; then
        cat -- "$log" >&2
        tail -n 20 "$driver_log" >&2
        return 1
    fi
    windows=$(timeout --kill-after=2s 15s xdotool search --sync --onlyvisible \
        --name '^CaskPort input smoke$') || return 1
    window=${windows%%$'\n'*}
    timeout --kill-after=2s 10s xdotool windowfocus --sync "$window" || return 1
    xdotool keydown Shift_L keydown 2 keyup 2 keyup Shift_L || return 1
    wait_for "$target" "$log" down:50 10 || return 1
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

timeout --kill-after=3s 10s "$wineserver" -k
wait "$target" || true
children[3]=''

overlay_results="$logs/overlay-summary.tsv"
printf 'scenario\tstep\tresult\n' > "$overlay_results"
emit_overlay() { printf '%s\t%s\t%s\n' "$1" "$2" "$3" | tee -a "$overlay_results"; }
as_win_z() { printf 'Z:%s' "${1//\//\\}"; }
has_pair()
{
    local file=$1 vk=$2
    tr -d '\r' < "$file" | awk -v key="$vk" '
        $0 == "down:" key { if (seq==0) seq=1; else seq=3; next }
        $0 == "up:" key { if (seq==1) seq=2; else seq=3 }
        END { exit (seq != 2) }'
}
expect_no_new_down()
{
    local file=$1 vk=$2
    ! grep -Fqx "down:$vk" <(tr -d '\r' < "$file")
}
run_overlay()
{
    local scenario=$1 rc=0 owner ownerlog signal reset exit_status
    start_probe us "overlay-$scenario" || { emit_overlay "$scenario" setup FAIL; return 1; }
    signal="$temp/signal-$scenario"
    reset="$temp/reset-$scenario"
    ownerlog="$logs/overlay-owner-$scenario.log"
    "$wine" "$temp/input.exe" --overlay-owner "$(as_win_z "$signal")" "$(as_win_z "$reset")" > "$ownerlog" 2>&1 &
    owner=$!
    children+=("$owner")
    if ! wait_for "$owner" "$ownerlog" owner-ready:1 15; then emit_overlay "$scenario" owner-setup FAIL; return 1; fi
    xdotool keydown b || return 1
    if ! wait_for "$target" "$log" down:66 5; then
        xdotool keyup b || true
        emit_overlay "$scenario" before-signal FAIL
        return 1
    fi
    touch -- "$signal" || return 1
    if ! wait_for "$owner" "$ownerlog" overlay-ready:1 15; then xdotool keyup b || true; return 1; fi
    xdotool keyup b || return 1
    xdotool key d || return 1
    if wait_for "$target" "$log" up:66 3; then emit_overlay "$scenario" held-key-release PASS
    else emit_overlay "$scenario" held-key-release FAIL; rc=1; fi
    sleep 0.6
    if expect_no_new_down "$log" 68; then emit_overlay "$scenario" new-press-while-signaled PASS
    else emit_overlay "$scenario" new-press-while-signaled FAIL; rc=1; fi
    if [[ $scenario == reset ]]; then
        # Longer than the crash recovery acceptance window. An age-only
        # disarm would break this legitimate long-running overlay.
        sleep 16
        if ! kill -0 "$owner" 2>/dev/null; then emit_overlay "$scenario" live-owner FAIL; return 1; fi
        xdotool key e || return 1
        sleep 0.6
        if expect_no_new_down "$log" 69; then emit_overlay "$scenario" live-owner-continues-suppression PASS
        else emit_overlay "$scenario" live-owner-continues-suppression FAIL; rc=1; fi
        touch -- "$reset" || return 1
        wait_for "$owner" "$ownerlog" overlay-reset:1 10 || { emit_overlay "$scenario" reset-ack FAIL; return 1; }
        kill -0 "$owner" 2>/dev/null || return 1
    else
        kill -KILL "$owner" || return 1
        exit_status=0
        wait "$owner" 2>/dev/null || exit_status=$?
        if (( exit_status != 137 )) || kill -0 "$owner" 2>/dev/null; then
            emit_overlay "$scenario" owner-death FAIL
            return 1
        fi
        emit_overlay "$scenario" owner-death PASS
        sleep 2
    fi
    if [[ "$(xdotool getwindowfocus)" != "$window" ]]; then emit_overlay "$scenario" focus-control FAIL; return 1; fi
    # One deliberate stroke; never combine a down and up from different tries.
    xdotool key f || return 1
    if wait_for "$target" "$log" up:70 15 && has_pair "$log" 70; then
        emit_overlay "$scenario" recovered-pair PASS
    else
        emit_overlay "$scenario" recovered-pair FAIL
        rc=1
    fi
    return "$rc"
}

for scenario in reset death; do
    if ! run_overlay "$scenario"; then layout_rc=1; fi
    timeout --kill-after=3s 10s "$wineserver" -k || true
    for pid in "${children[@]:4}"; do
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    done
    children=("${children[@]:0:4}")
done
exit "$layout_rc"
