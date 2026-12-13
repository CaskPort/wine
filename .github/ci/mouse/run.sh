#!/usr/bin/env bash
set -euo pipefail
if [[ ${GITHUB_ACTIONS:-} != true || ${RUNNER_ENVIRONMENT:-} != github-hosted ||
      $# != 3 || ! $3 =~ ^(32|64)$ ]]; then
    echo 'GitHub-hosted only: run.sh VERIFIED_INSTALL_ROOT NEW_LOG_DIR 32|64' >&2
    exit 2
fi
root=$(realpath -- "$1")
logs=$(realpath -m -- "$2")
here=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
mkdir -- "$logs"
work=$(mktemp -d)
unset DISPLAY WAYLAND_DISPLAY SWAYSOCK I3SOCK WAYLAND_SOCKET WINELOADER WINESERVER
unset WINEDLLPATH WINEARCH DBUS_SESSION_BUS_ADDRESS
export XDG_RUNTIME_DIR="$work" XDG_CONFIG_HOME="$work/config" WINEPREFIX="$work/prefix"
export WINELOADER="$root/bin/wine" WINESERVER="$root/bin/wineserver"
export WINEDLLOVERRIDES='winex11.drv,mscoree,mshtml=' WINEDEBUG=warn+waylanddrv
export WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_HEADLESS_OUTPUTS=1
export WLR_LIBINPUT_NO_DEVICES=1
test -x "$WINELOADER"
test -x "$WINESERVER"
cleanup() {
    timeout -k 2 8 "$WINESERVER" -k >> "$logs/wine.log" 2>&1 || :
    if [[ -n ${pid:-} ]]; then kill "$pid" 2>/dev/null || :; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
cc=i686-w64-mingw32-g++
if [[ $3 == 64 ]]; then cc=x86_64-w64-mingw32-g++; fi
"$cc" -std=c++17 -Wall -Wextra -static "$here/observer.cpp" -o "$work/observer.exe" \
    -lole32 -luuid -lgdi32 -luser32
sha256sum -- "$here/"{observer.cpp,seat.py,matrix.py,caption_wire.py,run.sh} "$work/observer.exe" \
    "$WINELOADER" "$WINESERVER" > "$logs/fixture.sha256"
cat > "$work/sway.conf" <<'CONF'
xwayland disable
output * mode 1280x800 scale 1
default_border none
default_floating_border none
focus_follows_mouse no
for_window [title="^CaskMouseObserver$"] floating enable, border none, move position center
CONF
sway -c "$work/sway.conf" > "$logs/sway.log" 2>&1 &
pid=$!
for _ in {1..100}; do
    for s in "$work"/sway-ipc.*.sock; do [[ ! -S $s ]] || export SWAYSOCK="$s"; done
    for s in "$work"/wayland-*; do [[ ! -S $s ]] || export WAYLAND_DISPLAY="${s##*/}"; done
    if [[ -n ${SWAYSOCK:-} && -n ${WAYLAND_DISPLAY:-} ]]; then break; fi
    kill -0 "$pid"
    sleep .1
done
: "${SWAYSOCK:?}" "${WAYLAND_DISPLAY:?}"
timeout -k 5 180 python3 -Bu "$here/matrix.py" "$work" "$logs" "$3" | tee "$logs/host.log"
