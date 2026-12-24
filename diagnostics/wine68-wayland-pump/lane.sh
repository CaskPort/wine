#!/usr/bin/env bash
set -euo pipefail
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted && $# == 2 ]]
root=$(realpath -- "$1")
logs=$(realpath -- "$2")
here=$(dirname -- "$(realpath -- "${BASH_SOURCE[0]}")")
work=$(mktemp -d)
unset DISPLAY WAYLAND_DISPLAY SWAYSOCK I3SOCK WAYLAND_SOCKET WINELOADER WINESERVER WINEDLLPATH WINEARCH DBUS_SESSION_BUS_ADDRESS
export XDG_RUNTIME_DIR="$work" XDG_CONFIG_HOME="$work/config" WINELOADER="$root/bin/wine" WINESERVER="$root/bin/wineserver"
export WINEDLLOVERRIDES='winex11.drv,mscoree,mshtml=' WINEDEBUG=-all WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_HEADLESS_OUTPUTS=1 WLR_LIBINPUT_NO_DEVICES=1
cleanup() {
  local prefix
  for prefix in "$work"/prefix-*; do
    [[ -d "$prefix" ]] || continue
    WINEPREFIX="$prefix" timeout -k 3 15 "$WINESERVER" -k || return 1
    WINEPREFIX="$prefix" timeout -k 3 15 "$WINESERVER" -w || return 1
  done
  if [[ -n ${pid:-} ]]; then kill "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; fi
  rm -rf -- "$work"
}
trap cleanup EXIT
i686-w64-mingw32-gcc -std=c11 -Wall -Wextra -Werror -static "$here/control.c" -o "$work/control-32.exe" -luser32
x86_64-w64-mingw32-gcc -std=c11 -Wall -Wextra -Werror -static "$here/control.c" -o "$work/control-64.exe" -luser32
i686-w64-mingw32-g++ -std=c++17 -Wall -Wextra -static "$here/observer.cpp" -o "$work/observer.exe" -lole32 -luuid -lgdi32 -luser32
sha256sum "$root/bin/wine" "$root/bin/wineserver" "$work/"*.exe > "$logs/tested.sha256"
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
timeout -k 5 1100 python3 -Bu "$here/run.py" "$work" "$logs" | tee "$logs/host.log"
