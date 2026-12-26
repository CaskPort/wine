#!/usr/bin/env bash
# One prep worker is one testbed lifetime. No actual SDL verdicts here.
set -euo pipefail
umask 077
[[ "${CASKPORT_SDL_PREP:-}" == 1 && "$#" == 5 ]]
install=$1 work=$2 prefix=$3 lane=$4 method=$5
base=$(dirname "$(realpath "${BASH_SOURCE[0]}")")
[[ "$work" == "$RUNNER_TEMP"/sdl-control.???????? && -d "$work" && ! -L "$work" &&
   "$prefix" == "$work"/prefix-* && ! -e "$prefix" && "$WINEPREFIX" == "$prefix" &&
   "$lane" == "$RUNNER_TEMP/results/"* && -d "$lane" && ! -L "$lane" &&
   "$install" == "$RUNNER_TEMP/install68" && -x "$install/bin/wine" && -x "$install/bin/wineserver" ]]
if [[ "$method" == synthetic ]]; then
    [[ -n "${UMOCKDEV_DIR:-}" && -d "$UMOCKDEV_DIR" ]]
else
    [[ "$method" == headless && -z "${UMOCKDEV_DIR:-}" ]]
fi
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
        timeout --kill-after=5s 30s "$install/bin/wineserver" "$flag" >>"$log" 2>&1 || return 1
    done
    rm -- "$work/unknown-server-state"
    printf 'PRIVATE_SERVER_QUIESCED\n' >> "$log"
}

rc=0
printf 'prep=%s\n' "$method" > "$lane/prep.txt"
    run_captured "$lane/bootstrap.log" 1048576 "$prefix" "$lane/bootstrap-cleanup.log" yes timeout --kill-after=5s 100s "$install/bin/wine" wineboot.exe -u || rc=$?
    if (( rc == 0 )); then
        # Failing implicit bootstrap previously left these DLLs unusable.
        for dll in system32/kernel32.dll system32/wow64.dll syswow64/kernel32.dll; do
            if ! [[ -s "$prefix/drive_c/windows/$dll" ]]; then
                printf 'BOOTSTRAP_MISSING %s\n' "$dll" >> "$lane/prep.txt"
                rc=1
            fi
        done
    fi
    if (( rc == 0 )); then
        for abi in 32 64; do
            run_captured "$lane/bootstrap-pe$abi.log" 1048576 "$prefix" "$lane/bootstrap-cleanup.log" no timeout --kill-after=5s 30s "$install/bin/wine" "$work/pe$abi.exe" || rc=$?
            if (( rc != 0 )); then break; fi
            if ! grep -Fxq "SDL_WINE_PE${abi}_STARTED" < <(tr -d '\r' < "$lane/bootstrap-pe$abi.log") ||
               ! grep -Fxq SDL_WINE_EXIT_OK < <(tr -d '\r' < "$lane/bootstrap-pe$abi.log"); then
                rc=1
                break
            fi
        done
    fi
    [[ ! -e "$work/unknown-server-state" ]] || exit 99
    printf 'bootstrap_result=%s\n' "$rc" >> "$lane/prep.txt"
    exit "$rc"
