#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ "$GITHUB_ACTIONS" == true && "$RUNNER_ENVIRONMENT" == github-hosted && $# == 2 ]]
install=$(realpath "$1"); out=$(realpath "$2")
base=$(dirname "$(realpath "${BASH_SOURCE[0]}")"); old="$base/../wine68-sdl-fallback"
[[ "$install" == "$RUNNER_TEMP/install68" && "$out" == "$RUNNER_TEMP/results" ]]
work=$(mktemp -d "$RUNNER_TEMP/sdl-control.XXXXXXXX")
cleanup() {
    [[ "$work" == "$RUNNER_TEMP"/sdl-control.???????? && -d "$work" && ! -L "$work" ]]
    if [[ ! -e "$work/unknown-server-state" ]]; then rm -rf -- "$work"; fi
}
trap cleanup EXIT
mkdir "$work/home" "$work/failed"
printf 'NOT_RUN: native synthetic event preflight pending\n' >"$out/status.txt"
# The previous SDL run established the forced-symbol-failure route; keep the
# staged host SDL and archive binaries unchanged and the failure DSO private.
bus="$install/lib/wine/x86_64-unix/winebus.so"
mapfile -t sonames < <(strings "$bus" | grep -E '^libSDL2[^/ ]*\.so(\.[0-9]+)*$' | sort -u)
[[ "${#sonames[@]}" == 1 && "${sonames[0]}" == libSDL2-2.0.so.0 ]]
hostlib=$(ldconfig -p | awk '$1=="libSDL2-2.0.so.0" && /x86-64/ {print $NF}')
[[ "$hostlib" == /lib/* || "$hostlib" == /usr/lib/* ]]
sha256sum "$bus" "$install/bin/wine" "$install/bin/wineserver" "$hostlib" >"$out/unchanged.sha"
gcc -std=c11 -Wall -Wextra -Werror -shared -fPIC -Wl,-soname,libSDL2-2.0.so.0 "$old/failing-sdl.c" -o "$work/failed/libSDL2-2.0.so.0"
gcc -std=c11 -Wall -Wextra -Werror "$old/loader-check.c" -ldl -o "$work/loader-check"
for abi in 32 64; do
    compiler=i686-w64-mingw32-gcc; [[ "$abi" == 32 ]] || compiler=x86_64-w64-mingw32-gcc
    "$compiler" -Wall -Wextra -Werror "$old/probe.c" -o "$work/pe$abi.exe"
    "$compiler" -Wall -Wextra -Werror "$base/hold.c" -o "$work/hold$abi.exe"
done
sha256sum "$work"/pe*.exe "$work"/hold*.exe "$work/failed/libSDL2-2.0.so.0" >"$out/fixtures.sha"
env -i HOME="$work/home" PATH=/usr/bin:/bin LC_ALL=C SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
    umockdev-wrapper env LD_LIBRARY_PATH="$work/failed" "$work/loader-check" libSDL2-2.0.so.0 failed >"$out/loader.log" 2>&1
grep -F 'LOADER_NEGATIVE_CONTROL PASS' "$out/loader.log"
env -i HOME="$work/home" PATH=/usr/bin:/bin LC_ALL=C timeout --kill-after=5s 30s \
    umockdev-wrapper python3 -B "$base/hotplug.py" >"$out/native-preflight.log" 2>&1
python3 -B "$base/test-oracle.py" "$out/native-preflight.log" | tee "$out/control.log"
printf 'NOT_RUN: four live Wine synthetic filter lanes pending\n' >"$out/status.txt"
failed=0
for abi in 32 64; do
    for mode in unset one; do
        lane="$out/pe$abi-$mode"; prefix="$work/prefix-$abi-$mode"; mkdir "$lane"
        rc=0
        env -i HOME="$work/home" PATH=/usr/bin:/bin LC_ALL=C RUNNER_TEMP="$RUNNER_TEMP" CASKPORT_SDL_PREP=1 \
            WINEPREFIX="$prefix" WINEDEBUG=-all WINELOADER="$install/bin/wine" WINESERVER="$install/bin/wineserver" \
            WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d' PROTON_NO_STEAMINPUT=0 \
            SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
            umockdev-run --device "$old/fixture.umockdev" -- bash "$old/prep-worker.sh" "$install" "$work" "$prefix" "$lane" synthetic || rc=$?
        if (( rc == 0 )); then
            env -i HOME="$work/home" PATH=/usr/bin:/bin LC_ALL=C RUNNER_TEMP="$RUNNER_TEMP" \
                WINEPREFIX="$prefix" WINEDEBUG=+hid WINELOADER="$install/bin/wine" WINESERVER="$install/bin/wineserver" \
                WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d' SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
                timeout --kill-after=5s 180s umockdev-wrapper python3 -B "$base/wine-lane.py" "$install" "$work" "$prefix" "$lane" "$abi" "$mode" >"$lane/driver.log" 2>&1 || rc=$?
        fi
        printf '%s\n' "$rc" >"$lane/exit.txt"
        [[ ! -e "$work/unknown-server-state" ]] || exit 99
        if [[ -d "$prefix" && ! -L "$prefix" ]]; then rm -rf -- "$prefix"; fi
        if (( rc != 0 )); then failed=1; fi
    done
done
sha256sum -c "$out/unchanged.sha" | tee "$out/unchanged-after.log"
if (( failed != 0 )); then printf 'FAIL: one or more live synthetic Steam filter lanes failed\n' >"$out/status.txt"; exit 1; fi
python3 -B "$base/test-oracle.py" "$out/native-preflight.log" "$out" | tee "$out/result.log"
printf 'PASS: PE32/64 live post-startup synthetic Steam filter unset and one; native add/remove/re-add preflight\n' >"$out/status.txt"
