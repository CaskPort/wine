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
python3 -B "$base/test-capture.py" | tee "$out/capture-selftest.log"
fixture="$base/fixture.umockdev"
# Synthetic-only visible device set and parent metadata before actual runs.
umockdev-run --device "$fixture" -- python3 -B "$base/precheck.py" >"$out/precheck.log" 2>&1
grep -Fx 'STEAMINPUT_FIXTURE status=PASS steam=1 pad=1' "$out/precheck.log"

# Capture only output, not all files written by Wine. Preserve caller return
# status and report an evidence overflow as an independent failure.
hives_valid() {
    local prefix=$1 hive header
    for hive in system.reg user.reg userdef.reg; do
        [[ -f "$prefix/$hive" && ! -L "$prefix/$hive" && -s "$prefix/$hive" ]] || return 1
        IFS= read -r header < "$prefix/$hive" || return 1
        [[ "$header" == 'WINE REGISTRY Version 2' ]] || return 1
    done
}

run_captured() {
    local logfile=$1 cap=$2 prefix=$3 cleanup_log=$4 check_registry=$5
    shift 5
    local pid rc=0 stop=0 registry=0 i
    touch "$work/unknown-server-state"
    python3 -B "$base/capture.py" "$logfile" "$cap" 150 90 -- "$@" &
    pid=$!
    # Do not wait for pipe EOF: quiesce when the actual direct command exits.
    for ((i=0;i<1600;i++)); do
        if [[ -s "$logfile.exit" ]] || ! kill -0 "$pid" 2>/dev/null; then break; fi
        sleep .1
    done
    if [[ "$check_registry" == yes && -s "$logfile.exit" ]] &&
       python3 -c 'import json,sys; sys.exit(json.load(open(sys.argv[1]))["producer_raw"] != 0)' "$logfile.exit"; then
        # Wait passively for the actual Valve/Wine registry persistence timer.
        # Never populate or alter the hives manually.
        for ((i=0;i<40;i++)); do
            if hives_valid "$prefix"; then break; fi
            sleep 1
        done
        if hives_valid "$prefix"; then
            printf 'REGISTRY_READY_BEFORE_QUIESCE\n' >> "$cleanup_log"
        else
            printf 'REGISTRY_NOT_READY_BEFORE_QUIESCE\n' >> "$cleanup_log"
            registry=1
        fi
    fi
    quiesce "$prefix" "$cleanup_log" || stop=$?
    wait "$pid" || rc=$?
    if (( stop != 0 )); then return 99; fi
    if (( registry != 0 )); then return 97; fi
    if [[ "$check_registry" == yes && "$rc" == 0 ]]; then
        if ! hives_valid "$prefix"; then
            printf 'REGISTRY_INVALID_AFTER_QUIESCE\n' >> "$cleanup_log"
            return 97
        fi
        printf 'REGISTRY_READY_AFTER_QUIESCE\n' >> "$cleanup_log"
    fi
    return "$rc"
}

quiesce() {
    local prefix=$1 log=$2
    local flag
    for flag in -k -w; do
        timeout --kill-after=5s 30s env -i HOME="$work/home" PATH=/usr/bin:/bin WINEPREFIX="$prefix" \
          "$install/bin/wineserver" "$flag" >>"$log" 2>&1 || return 1
    done
    rm -- "$work/unknown-server-state"
    printf 'PRIVATE_SERVER_QUIESCED\n' >> "$log"
}

# A fresh prefix boot and both real PE markers are a setup gate, not SDL evidence.
# Prepare with exactly the same method for every test prefix, with no failing DSO.
prepare_prefix() {
    local prefix=$1 lane=$2 method=$3
    local -a command=(
        env -i HOME="$work/home" PATH=/usr/bin:/bin LC_ALL=C
        RUNNER_TEMP="$RUNNER_TEMP" CASKPORT_SDL_PREP=1
        WINEPREFIX="$prefix" WINEDEBUG=-all WINELOADER="$install/bin/wine" WINESERVER="$install/bin/wineserver"
        WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d'
        PROTON_NO_STEAMINPUT=0 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy
    )
    [[ ! -e "$prefix" && ( "$method" == synthetic || "$method" == headless ) ]] || return 1
    if [[ "$method" == synthetic ]]; then command+=(umockdev-run --device "$fixture" --); fi
    command+=(bash "$base/prep-worker.sh" "$install" "$work" "$prefix" "$lane" "$method")
    "${command[@]}"
}

# Discriminate synthetic first. If the fixture prevents boot, use the known
# hosted headless boot path for every lane; actual SDL verdicts remain synthetic.
printf 'NOT_RUN: explicit prefix bootstrap discriminator pending\n' >"$out/status.txt"
method=synthetic
for candidate in synthetic headless; do
    method="$candidate"
    lane="$out/prep-$method"
    prefix="$work/prefix-prep-$method"
    mkdir "$lane"
    rc=0
    prepare_prefix "$prefix" "$lane" "$method" || rc=$?
    [[ ! -e "$work/unknown-server-state" ]]
    if [[ -d "$prefix" && ! -L "$prefix" ]]; then rm -rf -- "$prefix"; fi
    if (( rc == 0 )); then break; fi
done
if (( rc != 0 )); then
    printf 'SETUP_FAIL: neither synthetic nor hosted headless explicit bootstrap succeeded\n' >"$out/status.txt"
    exit 1
fi
printf 'SELECTED_PREP=%s\n' "$method" | tee "$out/prep-method.txt"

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
    # Prepare with the selected uniform boot method. Then test a new daemon
    # under synthetic umockdev only; its live SDL/WineBus logs decide the lane.
    prepare_prefix "$prefix" "$lane" "$method" || return $?
    run_captured "$lane/wine.log" 12582912 "$prefix" "$lane/cleanup.log" no timeout --kill-after=5s 120s env -i HOME="$work/home" PATH=/usr/bin:/bin LC_ALL=C \
        WINEPREFIX="$prefix" WINEDEBUG=+hid WINELOADER="$install/bin/wine" WINESERVER="$install/bin/wineserver" \
        WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d' PROTON_NO_STEAMINPUT=0 \
        SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy \
        umockdev-run --device "$fixture" -- env "${extra[@]}" "$install/bin/wine" "$work/pe$abi.exe" || rc=$?
    printf '%s\n' "$rc" >"$lane/exit.txt"
    [[ ! -e "$work/unknown-server-state" ]] || return 99
    [[ "$prefix" == "$work"/prefix-* && -d "$prefix" && ! -L "$prefix" ]]
    rm -rf -- "$prefix"
    printf 'PRIVATE_PREFIX_REMOVED\n' >>"$lane/cleanup.log"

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
sha256sum --check "$out/system-sdl-before.sha" | tee "$out/system-sdl-after.log"
sha256sum --check "$out/installed.sha" | tee "$out/installed-after.log"
if (( lane_status != 0 )); then
    printf 'SETUP_FAIL: one or more prepared lanes failed; see lane evidence\n' >"$out/status.txt"
    exit 1
fi
if ! python3 -B "$base/oracle.py" "$out" | tee "$out/oracle-result.log"; then
    printf 'FAIL: actual SDL lane oracle rejected evidence\n' >"$out/status.txt"
    exit 1
fi
printf 'PASS: actual Wine SDL initialization and forced symbol-failure; direct evdev scan and parity filter PE32 PE64\n' >"$out/status.txt"
