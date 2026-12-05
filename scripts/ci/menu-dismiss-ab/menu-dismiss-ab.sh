#!/usr/bin/env bash
# Synthetic X11 equivalent of the Picasa symptom; never uses the user's prefixes/display.
set -euo pipefail
if [[ $# != 4 ]]; then
    echo 'usage: menu-dismiss-ab.sh STOCK_INSTALL CASK_INSTALL PROBE_EXE LOG_ROOT' >&2
    exit 2
fi
stock=$(realpath -- "$1")
cask=$(realpath -- "$2")
exe=$(realpath -- "$3")
logs=$(realpath -m -- "$4")
mkdir -p -- "$logs"
tmp=$(mktemp -d)
target=0
prefix=
server=
wm=0
raw=0
cleanup_case()
{
    if [[ -n $prefix && -n $server ]]; then
        WINEPREFIX="$prefix" timeout --kill-after=2s 7s "$server" -k >/dev/null 2>&1 || true
    fi
    if (( target > 0 )); then
        kill "$target" 2>/dev/null || true
        wait "$target" 2>/dev/null || true
    fi
    target=0; prefix=; server=
}
cleanup()
{
    cleanup_case
    for child in "$raw" "$wm"; do
        if (( child > 0 )); then
            kill "$child" 2>/dev/null || true
            wait "$child" 2>/dev/null || true
        fi
    done
    rm -rf -- "$tmp"
}
trap cleanup EXIT
unset WAYLAND_DISPLAY WINEARCH WINEDLLOVERRIDES WINEDLLPATH WINELOADER WINESERVER
unset WINE_WAYLAND_STEAM_OVERLAY_LAYER DISABLE_WINE_WAYLAND_STEAM_OVERLAY_LAYER
export WINEDEBUG=-all,+event,+menu,+cursor
if [[ ${GITHUB_ACTIONS:-} == true && ${CASK_TEST_XVFB_INTERVENTION:-} == 1 && ${DISPLAY:-} =~ ^:[0-9]+$ ]]; then
    export CASK_PRIVATE_TEST_DISPLAY="$DISPLAY"
else
    unset CASK_PRIVATE_TEST_DISPLAY
fi
openbox --sm-disable > "$logs/wm.log" 2>&1 &
wm=$!
wait_for()
{
    local file=$1 needle=$2 duration=$3 limit=$((SECONDS+$3))
    while (( SECONDS < limit )); do
        if grep -E -- "$needle" "$file" > /dev/null 2>&1; then return 0; fi
        sleep 0.1
    done
    return 1
}
for i in $(seq 1 50); do
    if xprop -root _NET_SUPPORTING_WM_CHECK | grep -F 'window id #' >/dev/null; then break; fi
    kill -0 "$wm"
    sleep 0.1
done
xprop -root _NET_SUPPORTING_WM_CHECK | grep -F 'window id #' >/dev/null
stdbuf -oL xinput test-xi2 --root > "$logs/xinput-events.log" 2>&1 &
raw=$!
printf 'build\tscenario\tmode\ttest_result\n' > "$logs/summary.tsv"

# xinput test-xi2 identifies the action in the header and the mouse button
# separately as "detail: 1". Consume both matching raw records in order.
raw_left_pair()
{
    awk '
        /EVENT type / { event=0 }
        /EVENT type [0-9]+ [(]RawButtonPress[)]/ { event=1 }
        /EVENT type [0-9]+ [(]RawButtonRelease[)]/ { event=2 }
        /^[[:space:]]*detail:[[:space:]]*1[[:space:]]*$/ {
            if (event == 1) pressed=1
            else if (event == 2 && pressed) paired=1
        }
        END { exit !paired }
    ' "$1"
}

click_received()
{
    local log=$1 coords=$2 count
    wait_for "$log" "^left-down count=[0-9]+ pos=$coords " 5 || return 1
    count=$(sed -nE "s/^left-down count=([0-9]+) pos=$coords .*$/\\1/p" "$log" | tail -n 1)
    [[ $count =~ ^[0-9]+$ ]] || return 1
    wait_for "$log" "^left-up count=$count " 2
}

run_case()
{
    local build=$1 install=$2 scenario=$3 mode=$4 dir="$logs/$1-$3-$4"
    local stdout="$dir/win32.log" window windows expected count first_line initial_line
    mkdir -p -- "$dir"
    current="$install/bin/wine"
    server="$install/bin/wineserver"
    prefix="$tmp/$build-$scenario-$mode"
    export WINEPREFIX="$prefix" WINELOADER="$current" WINESERVER="$server"
    [[ -x $current && -x $server ]] || return 2
    printf '%s\n' prefix-bootstrap >> "$dir/stage.log"
    timeout --kill-after=5s 90s env -u DISPLAY WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml=' \
        "$current" cmd /d /c ver > "$dir/bootstrap.log" 2>&1 || return 2
    printf '%s\n' launch-window >> "$dir/stage.log"
    # Restart after the headless bootstrap so the GUI run does not share
    # lingering explorer or service processes from a headless session.
    timeout --kill-after=2s 12s "$server" -k >> "$dir/bootstrap.log" 2>&1 || return 2
    timeout --kill-after=2s 12s "$server" -w >> "$dir/bootstrap.log" 2>&1 || return 2
    WINEDLLOVERRIDES='mscoree,mshtml=' WINEDEBUG=-all,+event,+menu,+cursor,+loaddll \
        "$current" "$exe" "$mode" > "$stdout" 2> "$dir/wine-driver.log" &
    target=$!
    wait_for "$stdout" '^ready hwnd=' 60 || { xwininfo -root -tree > "$dir/startup-x11.log"; return 2; }
    windows=$(timeout --kill-after=2s 15s xdotool search --sync --onlyvisible \
        --name '^Wine fullscreen input probe$') || return 2
    window=${windows%%$'\n'*}
    timeout --kill-after=2s 10s xdotool windowfocus --sync "$window" || return 2
    printf '%s\n' control-click >> "$dir/stage.log"
    initial_line=$(wc -l < "$logs/xinput-events.log")
    timeout 5s xdotool mousemove 530 375 || return 2
    "$POINTER_CHILD" > "$dir/pointer-before.log" || return 3
    xdotool click 1 || return 2
    wait_for "$stdout" '^left-down count=1 pos=530,375 ' 8 || return 2
    wait_for "$stdout" '^left-up count=1 ' 3 || return 2
    sleep 0.25
    tail -n "+$((initial_line + 1))" "$logs/xinput-events.log" > "$dir/raw-control.log"
    raw_left_pair "$dir/raw-control.log" || return 3
    printf '%s\n' open-menu >> "$dir/stage.log"
    xdotool mousemove 510 372 click 3 || return 2
    wait_for "$stdout" '^popup-open pos=510,372' 8 || return 2
    xwininfo -root -tree > "$dir/x11-when-open.log"
    if [[ $scenario == outside-click ]]; then
        xdotool mousemove 370 365 click 1 || return 2
        expected='^popup-return item=0 '
    else
        # Select a menu item with XTest keyboard; proves selection dismissal is distinct
        # from clicking outside, but is not a mouse-over-menu control.
        xdotool key Home Return || return 2
        expected='^popup-return item=1001 '
    fi
    wait_for "$stdout" "$expected" 8 || return 2
    xwininfo -root -tree > "$dir/x11-after-dismiss.log"
    # Coordinates differ from both the initial and dismissal clicks.
    sleep 0.25
    first_line=$(wc -l < "$logs/xinput-events.log")
    timeout 5s xdotool mousemove 498 380 || return 2
    "$POINTER_CHILD" > "$dir/pointer-after.log" || return 3
    xdotool click 1 || return 2
    sleep 0.35
    tail -n "+$((first_line + 1))" "$logs/xinput-events.log" > "$dir/raw-after-dismiss.log"
    raw_left_pair "$dir/raw-after-dismiss.log" || return 3
    if click_received "$stdout" 498,380; then return 0; fi

    # Test a second click at another point with no state change. The actual
    # intervention is only meaningful if two independent raw pairs are lost.
    timeout 5s xdotool mousemove 494 382 || return 3
    "$POINTER_CHILD" > "$dir/pointer-control.log" || return 3
    first_line=$(wc -l < "$logs/xinput-events.log")
    xdotool click 1 || return 3
    sleep 0.35
    tail -n "+$((first_line + 1))" "$logs/xinput-events.log" > "$dir/raw-control-retry.log"
    raw_left_pair "$dir/raw-control-retry.log" || return 3
    if click_received "$stdout" 494,382; then return 4; fi

    local clip previous
    clip=$(sed -nE 's/^xid=(0x[0-9a-f]+) class=InputOnly .* child=0x0$/\1/p' "$dir/pointer-control.log")
    previous=$(sed -nE 's/^xid=(0x[0-9a-f]+) class=InputOnly .* child=0x0$/\1/p' "$dir/pointer-after.log")
    [[ $clip =~ ^0x[0-9a-f]+$ && $clip == "$previous" ]] || return 5
    "$POINTER_CHILD" unmap-fixture-inputonly "$clip" > "$dir/unmap.log" || return 5
    timeout 5s xdotool mousemove 490 384 || return 5
    "$POINTER_CHILD" > "$dir/pointer-recovery.log" || return 5
    first_line=$(wc -l < "$logs/xinput-events.log")
    xdotool click 1 || return 5
    sleep 0.35
    tail -n "+$((first_line + 1))" "$logs/xinput-events.log" > "$dir/raw-recovery.log"
    raw_left_pair "$dir/raw-recovery.log" || return 5
    if click_received "$stdout" 490,384; then return 6; fi
    return 1
}

status=0
for pair in stock cask; do
    install=$stock
    [[ $pair != cask ]] || install=$cask
    for scenario in outside-click menu-item; do
      for mode in narrow-clip fullscreen; do
        rc=0
        run_case "$pair" "$install" "$scenario" "$mode" || rc=$?
        cleanup_case
        case $rc in
            0) result=PASS ;;
            1) result=MISSING_AFTER_VERIFIED_UNMAP; status=1 ;;
            4) result=SECOND_CLICK_RECOVERED_WITHOUT_UNMAP; status=1 ;;
            5) result=CLICK_LOST_UNMAP_OR_RECOVERY_UNVERIFIED; status=1 ;;
            6) result=CLICK_RECOVERED_AFTER_UNMAP; status=1 ;;
            3) result=MISSING_XINPUT_EVIDENCE; status=1 ;;
            *) result=SETUP_OR_CONTROL_FAILED; status=1 ;;
        esac
        printf '%s\t%s\t%s\t%s\n' "$pair" "$scenario" "$mode" "$result" | tee -a "$logs/summary.tsv"
      done
    done
done
exit "$status"
