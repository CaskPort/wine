#!/bin/bash
set -euo pipefail
[[ "$RUNNER_ENVIRONMENT" == github-hosted && "$GITHUB_ACTIONS" == true && $# == 1 ]]
here=$(dirname "$(realpath "${BASH_SOURCE[0]}")")
out=$(realpath -m "$1"); [[ ! -e "$out" && "$out" == "$RUNNER_TEMP/"* ]];mkdir -m 700 "$out"
# Noble 13.0.0 package ABI checked against exact upstream source. Fail
# closed on version/visibility differences instead of pretending a touch test.
[[ "$(pkg-config --modversion libweston-13)" == 13.0.0 ]]
weston --version | grep -E '^weston 13[.]0[.]0$'
dpkg-query -W weston libweston-13-0 libweston-13-dev libwayland-dev > "$out/package-versions.txt"
libdir=$(pkg-config --variable=libdir libweston-13)
lib=$(realpath "$libdir/libweston-13.so")
nm -D --defined-only "$lib" > "$out/weston-symbols.txt"
for sym in weston_seat_init weston_seat_release weston_seat_init_pointer weston_seat_init_keyboard \
    weston_seat_init_touch weston_touch_create_touch_device weston_touch_device_destroy \
    notify_touch_normalized notify_touch_frame weston_compositor_pick_view \
    weston_surface_get_main_surface weston_surface_get_desktop_surface weston_desktop_surface_get_title \
    weston_coord_global_to_surface; do
    grep -Eq "[[:space:]]T $sym(@@[^[:space:]]+)?$" "$out/weston-symbols.txt"
done
test -f "$libdir/weston/kiosk-shell.so"
test -f "$libdir/libweston-13/headless-backend.so"
gcc -std=c11 -Wall -Wextra -Werror -fPIC -shared -Wl,--no-undefined \
    $(pkg-config --cflags libweston-13 wayland-server) "$here/touch-module.c" \
    -o "$out/touch-module.so" $(pkg-config --libs libweston-13 wayland-server)
for abi in 32 64; do
    cc=i686-w64-mingw32-gcc;[[ "$abi" == 32 ]] || cc=x86_64-w64-mingw32-gcc
    "$cc" -std=c11 -Wall -Wextra -Werror -static "$here/observer.c" -o "$out/observer-$abi.exe" -luser32
done
file "$out/observer-32.exe" | grep -F 'PE32 executable'
file "$out/observer-64.exe" | grep -F 'PE32+ executable'
sha256sum "$out"/touch-module.so "$out"/observer-*.exe > "$out/build.sha256"
PYTHONDONTWRITEBYTECODE=1 python3 "$here/test_oracle.py" > "$out/oracle-selftest.txt"
grep -Fx 'TOUCH_ORACLE_PASS 1 normal +1 ID-specific red +10 negative controls (synthetic)' "$out/oracle-selftest.txt"
echo WESTON_TOUCH_FIXTURE_BUILD_PASS
