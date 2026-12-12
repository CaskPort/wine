#!/usr/bin/env bash
set -eu
runtime=$1
find "$runtime" -name "*preloader*" -print
binary=$2
dir=$(mktemp -d)
export XDG_RUNTIME_DIR="$dir" WAYLAND_DISPLAY=rust-synthetic WINEPREFIX="$dir/prefix" WINEARCH=wow64
export WINELOADER="$runtime/bin/wine" WINESERVER="$runtime/bin/wineserver"
export WINE_GRAPHICS_DRIVER=wayland
export WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml='
unset DISPLAY CP_FRAME_ONCE
weston --backend=headless-backend.so --width=1280 --height=720 --socket="$WAYLAND_DISPLAY" --idle-time=0 --no-config --log="$dir/weston.log" &
weston_pid=$!
trap '"$WINESERVER" -k || true; kill "$weston_pid" 2>/dev/null || true' EXIT
for i in {1..100}; do
  if [[ -S "$dir/$WAYLAND_DISPLAY" ]]; then break; fi
  sleep .1
done
test -S "$dir/$WAYLAND_DISPLAY"
"$WINELOADER" wineboot -u
for i in {1..400}; do test ! -f "$WINEPREFIX/system.reg" || break; sleep .1; done
test -f "$WINEPREFIX/system.reg"
i686-w64-mingw32-gcc -Wall -Werror -Wl,--file-alignment,4096 tests/reader-win.c -o "$dir/screen.exe" -luser32 -lgdi32
i686-w64-mingw32-gcc -Wall -Werror -Wl,--file-alignment,4096 -DDESKTOP tests/reader-win.c -o "$dir/desktop.exe" -luser32 -lgdi32
dbus-run-session -- /usr/bin/python3 tests/integration.py "$binary" --wine "$runtime" --prefix "$WINEPREFIX" --clients "$dir/screen.exe" "$dir/desktop.exe"
