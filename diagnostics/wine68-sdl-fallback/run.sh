#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ "$GITHUB_ACTIONS" == true && "$RUNNER_ENVIRONMENT" == github-hosted && $# == 2 ]]
install=$(realpath "$1")
out=$(realpath "$2")
base=$(dirname "$(realpath "${BASH_SOURCE[0]}")")
[[ "$install" == "$RUNNER_TEMP/install68" && "$out" == "$RUNNER_TEMP/results" && -d "$out" ]]
[[ -x "$install/bin/wine" && -x "$install/bin/wineserver" ]]
bus="$install/lib/wine/x86_64-unix/winebus.so"
[[ -s "$bus" ]]
printf 'NOT_RUN: fixture controls pending\n' >"$out/status.txt"
work=$(mktemp -d "$RUNNER_TEMP/sdl-control.XXXXXXXX")
cleanup() {
    [[ "$work" == "$RUNNER_TEMP"/sdl-control.???????? && -d "$work" && ! -L "$work" ]]
    if [[ ! -e "$work/unknown-server-state" ]]; then rm -rf -- "$work"; fi
}
trap cleanup EXIT
mkdir "$work/failed" "$work/home"
# Pin the actual loaded SDL SONAME from the existing package. Never patch it.
mapfile -t sonames < <(strings "$bus" | grep -E '^libSDL2[^/ ]*\.so(\.[0-9]+)*$' | sort -u)
[[ "${#sonames[@]}" == 1 && "${sonames[0]}" == libSDL2-2.0.so.0 ]]
soname="${sonames[0]}"
hostlib=$(ldconfig -p | awk -v lib="$soname" '$1==lib && /x86-64/ {print $NF}')
[[ "$hostlib" == /lib/* || "$hostlib" == /usr/lib/* ]]
[[ -f "$hostlib" ]]
sha256sum "$hostlib" >"$out/system-sdl-before.sha"
sha256sum "$bus" "$install/bin/wine" "$install/bin/wineserver" >"$out/installed.sha"
gcc -std=c11 -Wall -Wextra -Werror -shared -fPIC -Wl,-soname,"$soname" "$base/failing-sdl.c" -o "$work/failed/$soname"
gcc -std=c11 -Wall -Wextra -Werror "$base/loader-check.c" -ldl -o "$work/loader-check"
i686-w64-mingw32-gcc -Wall -Wextra -Werror "$base/probe.c" -o "$work/pe32.exe"
x86_64-w64-mingw32-gcc -Wall -Wextra -Werror "$base/probe.c" -o "$work/pe64.exe"
sha256sum "$work"/pe*.exe "$work/failed/$soname" >"$out/fixtures.sha"
printf '%s\n' "$soname" >"$out/soname.txt"
python3 -B "$base/test-oracle.py" | tee "$out/oracle-selftest.log"
fixture="$base/fixture.umockdev"
# Synthetic-only visible device set and parent metadata before actual runs.
umockdev-run --device "$fixture" -- python3 -B "$base/precheck.py" >"$out/precheck.log" 2>&1
grep -Fx 'STEAMINPUT_FIXTURE status=PASS steam=1 pad=1' "$out/precheck.log"

run_one() (
    set -euo pipefail
    local abi=$1 mode=$2 lane="$out/pe$1-$2"
    local prefix="$work/prefix-$abi-$mode" rc=0
    mkdir "$lane"
    local -a extra=()
    if [[ "$mode" == failed ]]; then extra=("LD_LIBRARY_PATH=$work/failed"); fi
    # Run the loader control in the same synthetic environment but a separate process.
    env -i HOME="$work/home" PATH=/usr/bin:/bin LC_ALL=C \
      SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
      umockdev-run --device "$fixture" -- env "${extra[@]}" "$work/loader-check" "$soname" "$mode" \
      >"$lane/loader.log" 2>&1
    local expected="POSITIVE"
    [[ "$mode" == failed ]] && expected="NEGATIVE"
    grep -F "LOADER_${expected}_CONTROL PASS" "$lane/loader.log"
    # Separate fresh WoW64 prefixes, actual PE image launch, no existing daemon.
    # Explicit PROTON_NO_STEAMINPUT=0 is held fixed across both SDL controls.
    touch "$work/unknown-server-state"
    (
      ulimit -f 16384
      timeout --kill-after=5s 120s env -i HOME="$work/home" PATH=/usr/bin:/bin LC_ALL=C \
        WINEPREFIX="$prefix" WINEDEBUG=+hid WINELOADER="$install/bin/wine" WINESERVER="$install/bin/wineserver" \
        WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d' PROTON_NO_STEAMINPUT=0 \
        SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
        umockdev-run --device "$fixture" -- env "${extra[@]}" "$install/bin/wine" "$work/pe$abi.exe"
    ) >"$lane/wine.log" 2>&1 || rc=$?
    printf '%s\n' "$rc" >"$lane/exit.txt"
    # Do not continue on unknown daemon state.
    for flag in -k -w; do
      timeout --kill-after=5s 30s env -i HOME="$work/home" PATH=/usr/bin:/bin WINEPREFIX="$prefix" \
        "$install/bin/wineserver" "$flag" >>"$lane/cleanup.log" 2>&1
    done
    [[ "$prefix" == "$work"/prefix-* && -d "$prefix" && ! -L "$prefix" ]]
    rm -rf -- "$prefix"
    printf 'PRIVATE_PREFIX_REMOVED\n' >>"$lane/cleanup.log"
    rm -- "$work/unknown-server-state"
)
printf 'NOT_RUN: native Wine SDL lanes pending\n' >"$out/status.txt"
lane_status=0
for abi in 32 64; do
    for mode in normal failed; do
        set +e
        run_one "$abi" "$mode"
        rc=$?
        set -e
        printf 'PE%s %s setup/cleanup=%s\n' "$abi" "$mode" "$rc" >>"$out/lanes.txt"
        if (( rc != 0 )); then lane_status=1; fi
        # Never continue with an unquiesced server.
        [[ ! -e "$work/unknown-server-state" ]]
    done
done
[[ "$lane_status" == 0 ]]
sha256sum --check "$out/system-sdl-before.sha" | tee "$out/system-sdl-after.log"
sha256sum --check "$out/installed.sha" | tee "$out/installed-after.log"
python3 -B "$base/oracle.py" "$out" | tee "$out/oracle-result.log"
printf 'PASS: actual Wine SDL initialization and forced symbol-failure; direct evdev scan and parity filter PE32 PE64\n' >"$out/status.txt"
