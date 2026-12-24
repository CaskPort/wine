#!/bin/bash
set -euo pipefail
[[ "$GITHUB_ACTIONS" == true && "$RUNNER_ENVIRONMENT" == github-hosted && $# == 4 ]]
root=$(realpath "$1"); fixtures=$(realpath "$2"); abi=$3;out=$(realpath -m "$4")
[[ "$root" == "$RUNNER_TEMP/"* && "$fixtures" == "$RUNNER_TEMP/"* && "$out" == "$RUNNER_TEMP/"* &&
   ! -e "$out" && ( "$abi" == 32 || "$abi" == 64 ) ]]
here=$(dirname "$(realpath "${BASH_SOURCE[0]}")")
mkdir -m 700 "$out"
work=$(mktemp -d "$RUNNER_TEMP/touch-$abi.XXXXXXXX");mkdir -m 700 "$work/runtime" "$work/home" "$work/config"
unset DISPLAY WAYLAND_DISPLAY WAYLAND_SOCKET WINELOADER WINESERVER WINEDLLPATH WINEARCH DBUS_SESSION_BUS_ADDRESS
export HOME="$work/home" XDG_CONFIG_HOME="$work/config" WINEPREFIX="$work/prefix"
export WINELOADER="$root/bin/wine" WINESERVER="$root/bin/wineserver"
export WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d' WINEDEBUG=-all
cleanup(){
    rc=$?
    quiesced=1
    for opt in -k -w;do
        WINEPREFIX="$work/prefix" timeout -k 3 25 "$WINESERVER" "$opt" >>"$out/cleanup.log" 2>&1 || { rc=1; quiesced=0; }
    done
    if [[ -n "${pid:-}" ]];then kill "$pid" 2>/dev/null || true;wait "$pid" 2>/dev/null || true;fi
    if [[ "$quiesced" == 1 && "$work" == "$RUNNER_TEMP"/touch-"$abi".???????? && -d "$work" && ! -L "$work" ]];then
        if rm -rf -- "$work" && [[ ! -e "$work" && ! -L "$work" ]];then
            echo PRIVATE_PREFIX_REMOVED >>"$out/cleanup.log"
        else rc=1;fi
    else rc=1; echo PRIVATE_PREFIX_RETAINED_NO_QUIESCENCE_OR_SCOPE >>"$out/cleanup.log";fi
    exit "$rc"
}
trap cleanup EXIT
: >"$out/cleanup.log"
[[ -x "$WINELOADER" && -x "$WINESERVER" && -s "$fixtures/touch-module.so" ]]
so="$root/lib/wine/x86_64-unix/winewayland.so"
[[ -s "$so" ]]
ldd "$so" > "$out/wayland-ldd.txt"
! grep -F 'not found' "$out/wayland-ldd.txt"
sha256sum "$WINELOADER" "$WINESERVER" "$so" "$fixtures/touch-module.so" "$fixtures/observer-$abi.exe" >"$out/tested.sha256"
# Fresh prefix boot before any private compositor so there is no interactive addon UI.
env -u XDG_RUNTIME_DIR timeout -k 5 120 "$WINELOADER" wineboot.exe -u >"$out/bootstrap.log" 2>&1
timeout -k 3 25 "$WINESERVER" -k >>"$out/cleanup.log" 2>&1
timeout -k 3 25 "$WINESERVER" -w >>"$out/cleanup.log" 2>&1
export XDG_RUNTIME_DIR="$work/runtime" WAYLAND_DISPLAY=cask-touch CASKPORT_PRIVATE_TOUCH_TEST=1
export WINEDLLOVERRIDES='winex11.drv,mscoree,mshtml,winemenubuilder.exe=d'
weston --backend=headless-backend.so --renderer=pixman --shell=kiosk-shell.so \
    --width=800 --height=600 --scale=1 --socket=cask-touch --no-config --idle-time=0 \
    --modules="$fixtures/touch-module.so" --log="$out/weston.log" >"$out/weston-console.log" 2>&1 &
pid=$!
for _ in {1..100};do
    if [[ -S "$XDG_RUNTIME_DIR/cask-touch" ]] && grep -Fq CASK_TOUCH_SEAT_READY "$out/weston.log";then break;fi
    kill -0 "$pid";sleep .1
done
[[ -S "$XDG_RUNTIME_DIR/cask-touch" ]] && grep -Fq CASK_TOUCH_SEAT_READY "$out/weston.log"
python3 "$here/registry.py" "$XDG_RUNTIME_DIR/cask-touch" | tee "$out/registry.txt"
timeout -k 10 120 python3 -Bu "$here/run.py" "$root" "$fixtures" "$abi" "$work" "$out" | tee "$out/result.txt"
