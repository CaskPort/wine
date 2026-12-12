#!/usr/bin/env bash
set -euo pipefail
d=$PWD/.github/diagnostics/frame
export XDG_RUNTIME_DIR WINEPREFIX WINEDLLOVERRIDES='mscoree,mshtml=' WINEDEBUG=-all
XDG_RUNTIME_DIR=$(mktemp -d)
export WAYLAND_DISPLAY=diagnostic
unset DISPLAY WINEPREFIX
weston --backend=headless-backend.so --width=1280 --height=720 --socket=diagnostic \
    --idle-time=0 --no-config --log="$XDG_RUNTIME_DIR/weston.log" &
west=$!
server="$PWD/server/wineserver"
xvfb=
cleanup() {
    local code=$?
    trap - EXIT
    if [[ -n ${WINEPREFIX:-} && -x "$server" ]]; then
        timeout 10 "$server" -k || true
    fi
    if [[ -n $xvfb ]]; then kill "$xvfb" 2>/dev/null || true; fi
    kill "$west" 2>/dev/null || true
    exit "$code"
}
trap cleanup EXIT
test -x "$server"
for i in {1..100}; do
    if [[ -S "$XDG_RUNTIME_DIR/diagnostic" ]]; then break; fi
    sleep .1
done
test -S "$XDG_RUNTIME_DIR/diagnostic" || { cat "$XDG_RUNTIME_DIR/weston.log"; exit 1; }
for client in screen desktop; do
    i686-w64-mingw32-gcc -Wall -Werror "$d/$client.c" -o "$client.exe" -luser32 -lgdi32
    file "$client.exe" | grep 'PE32 executable'
done
for backend in wayland x11; do
    export WINEPREFIX="$XDG_RUNTIME_DIR/prefix-$backend"
    export WINE_GRAPHICS_DRIVER="$backend"
    if [[ $backend == x11 ]]; then
        unset WAYLAND_DISPLAY
        export DISPLAY=:89
        Xvfb :89 -screen 0 1280x720x24 -nolisten tcp -noreset &
        xvfb=$!
        sleep 1
        kill -0 "$xvfb"
    fi
    timeout 120 ./wine wineboot -u
    for client in screen desktop; do
        for mode in off declined frame; do
            echo "$client $backend $mode"
            log="$XDG_RUNTIME_DIR/$backend-$client-$mode"
            WINEDEBUG=-all,+loaddll timeout 45 python3 "$d/fixture.py" "$mode" \
                "$PWD/wine" "$PWD/$client.exe" >"$log" 2>"$log.stderr" || {
                    rc=$?; tail -40 "$log.stderr"; cat "$log"; exit "$rc";
                }
            grep -i "wine${backend}.drv" "$log.stderr" | head -1 || {
                grep -i "wine${backend}.drv" "$log.stderr" >/dev/null || exit 1
            }
            cat "$log"
        done
    done
    python3 "$d/verify.py" "$XDG_RUNTIME_DIR" "$backend"
    timeout 15 "$server" -k
    unset WINEPREFIX
done
python3 "$d/verify.py" "$XDG_RUNTIME_DIR"
