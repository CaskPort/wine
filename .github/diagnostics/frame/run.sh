#!/usr/bin/env bash
set -euo pipefail
d=$PWD/.github/diagnostics/frame
export XDG_RUNTIME_DIR WINEPREFIX WINEDLLOVERRIDES='mscoree,mshtml=' WINEDEBUG=-all
XDG_RUNTIME_DIR=$(mktemp -d)
export WAYLAND_DISPLAY=diagnostic
unset DISPLAY
weston --backend=headless-backend.so --width=1280 --height=720 --socket=diagnostic \
    --idle-time=0 --no-config --log="$XDG_RUNTIME_DIR/weston.log" &
west=$!
trap 'kill "$west" 2>/dev/null || true' EXIT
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
    WINEPREFIX="$XDG_RUNTIME_DIR/prefix-$backend"
    export WINE_GRAPHICS_DRIVER="$backend"
    if [[ $backend == x11 ]]; then
        unset WAYLAND_DISPLAY
        export DISPLAY=:89
        Xvfb :89 -screen 0 1280x720x24 -nolisten tcp -noreset &
        sleep 1
    fi
    timeout 120 ./wine wineboot -u
    for client in screen desktop; do
        for mode in off declined frame; do
            echo "$client $backend $mode"
            log="$XDG_RUNTIME_DIR/$backend-$client-$mode"
            WINEDEBUG=-all,+loaddll timeout 45 python3 "$d/fixture.py" "$mode" \
                "$PWD/wine" "$PWD/$client.exe" >"$log" 2>"$log.stderr" || {
                    tail -40 "$log.stderr"; cat "$log"; exit 1;
                }
            grep -i "wine${backend}.drv" "$log.stderr" | head -1 || {
                grep -i "wine${backend}.drv" "$log.stderr" >/dev/null || exit 1
            }
            cat "$log"
        done
    done
    ./wineserver -k
done
python3 "$d/verify.py" "$XDG_RUNTIME_DIR"
