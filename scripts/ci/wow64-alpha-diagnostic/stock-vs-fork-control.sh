#!/usr/bin/env bash
# Called from the existing native harness only for a separately approved pair.
# Neither arm supplies the primary composited-alpha verdict.
bundle_seed_prefix() {
    local label="$1" exe_dir="$2" seed_dir="$3"
    install=$exe_dir
    rm -rf -- "$WINEPREFIX" && mkdir -m 700 -- "$WINEPREFIX" || return 2
    WINEDEBUG=-all wine_native reg add 'HKCU\Software\Wine\Drivers' /v Graphics /d wayland /f \
        >"$logs/$label-registry.log" 2>&1 || return 2
    WINEDEBUG=-all wine_native reg query 'HKCU\Software\Wine\Drivers' /v Graphics \
        >>"$logs/$label-registry.log" 2>&1 || return 2
    grep -Eiq 'Graphics[[:space:]]+REG_SZ[[:space:]]+wayland' "$logs/$label-registry.log" || return 2
    width_stop_fixture "$label-seed" && cp -a --reflink=auto -- "$WINEPREFIX/." "$seed_dir/"
}

bundle_measure() {
    local label="$1" exe_dir="$2" seed_dir="$3" tick rc=0 capture_attempt=false
    local host_seen native_seen
    install=$exe_dir
    queue_result=UNVERIFIED
    visual_result=UNVERIFIED
    rm -rf -- "$WINEPREFIX" && mkdir -m 700 -- "$WINEPREFIX" || return 2
    cp -a --reflink=auto -- "$seed_dir/." "$WINEPREFIX/" && clear_plain_capture || return 2
    WINEDEBUG=-all,+loaddll,+waylanddrv WAYLAND_DEBUG=client \
      env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET "$install/bin/wine" "$exe" --plain-framed-width-probe \
      >"$logs/$label-win32.log" 2>"$logs/$label-native.log" &
    target=$!
    tick=$SECONDS
    while kill -0 "$target" 2>/dev/null && (( SECONDS - tick < 15 )); do
        if [[ "$capture_attempt" == false ]] &&
            grep -Eq '^opaque-gdi=1 .*bits=32$' <(tr -d '\r' <"$logs/$label-win32.log") &&
            width_fixture_committed "$logs/$label-native.log"; then
            capture_attempt=true
            sleep 0.6
            if kill -0 "$target" 2>/dev/null && width_fixture_committed "$logs/$label-native.log" &&
                capture "$logs/$label-host.ppm" && native_capture "$label-native" &&
                kill -0 "$target" 2>/dev/null && width_fixture_committed "$logs/$label-native.log"; then
                host_seen=$(width_read_markers "$label-host")
                native_seen=$(width_read_markers "$label-native")
                if [[ "$host_seen" == "$native_seen" ]]; then visual_result=$host_seen; fi
            fi
        fi
        sleep 0.15
    done
    if kill -0 "$target" 2>/dev/null; then
        width_stop_fixture "$label-timeout" || return 2
        return 0
    fi
    wait "$target" || rc=$?
    target=''
    width_stop_fixture "$label-complete" || return 2

    bundle_classify_queue "$label" "$rc"
}

bundle_classify_queue() {
    local label="$1" rc="$2"
    # Keep the prefix of the actual trace *before* destruction — rapid
    # GetMessage failure may fall entirely between host poll samples.
    sed '/PE_WIDTH_LIFECYCLE event=fixture-destroy-begins/,$d' \
        "$logs/$label-native.log" > "$logs/$label-pre-destroy.log"
    grep -Eq '^opaque-gdi=1 .*bits=32$' <(tr -d '\r' <"$logs/$label-win32.log") &&
        grep -Fxq visible <(tr -d '\r' <"$logs/$label-win32.log") &&
        grep -Eiq '(winewayland\.drv|winewayland\.so|waylanddrv:.*wl_display=)' "$logs/$label-pre-destroy.log" &&
        width_fixture_committed "$logs/$label-pre-destroy.log" || return 0
    local life="$logs/$label-pre-destroy.log"
    grep -q '^PE_WIDTH_LIFECYCLE event=loop-enter ' "$life" || return 0
    if grep -Eq '^PE_WIDTH_LIFECYCLE event=(wm-close|wm-quit|getmessage-error) ' "$life"; then
        if (( rc == 2 )) &&
            grep -q '^PE_WIDTH_LIFECYCLE event=getmessage-error ' "$life" &&
            ! grep -Eq '^PE_WIDTH_LIFECYCLE event=(wm-close|wm-quit) ' "$life"; then
            queue_result=GETMESSAGE_ERROR
        fi
    elif (( rc == 0 )) && grep -q '^PE_WIDTH_LIFECYCLE event=hold-timer ' "$life"; then
        queue_result=QUEUE_TIMER_REACHED
    fi
}

run_stock_fork_control() {
    local stock="$1" fork="$install" stock_seed fork_seed arm name
    local queue_result visual_result
    local -A expected=() imgs=( [stock]="$stock" [fork]="$fork" ) seeds=()
    unset CASK_WIDTH_QUEUE_SENTINEL
    if [[ ! -x "$stock/bin/wine" || ! -x "$stock/bin/wineserver" || "$stock" == "$fork" ]] ||
        ! command -v weston-screenshooter >/dev/null || ! command -v convert >/dev/null ||
        ! python3 "$d/wayland_pixels.py" stock "$logs/stock-host.ppm" >/dev/null ||
        ! python3 "$d/wayland_pixels.py" stock "$logs/stock-native.ppm" >/dev/null; then
        echo 'STOCK_CONTROL_UNVERIFIED: verified installs or stock compositor witness missing'
        return 2
    fi
    width_stop_fixture fork-registry || return 2
    fork_seed=$(mktemp -d "$XDG_RUNTIME_DIR/fork-seed.XXXXXX") || return 2
    stock_seed=$(mktemp -d "$XDG_RUNTIME_DIR/stock-seed.XXXXXX") || return 2
    # Seed independently with each installation. No prefix is shared across
    # wineserver implementations; every run still uses the same absolute path.
    bundle_seed_prefix fork "$fork" "$fork_seed" && bundle_seed_prefix stock "$stock" "$stock_seed" ||
        { echo 'STOCK_CONTROL_UNVERIFIED: candidate prefix setup or clean stop failed'; return 2; }
    seeds=( [stock]="$stock_seed" [fork]="$fork_seed" )
    for arm in fork stock; do
        name="$arm-a"
        bundle_measure "$name" "${imgs[$arm]}" "${seeds[$arm]}" ||
            { echo 'STOCK_CONTROL_UNVERIFIED: candidate isolation or backdrop failed'; return 2; }
        expected[$arm]=$queue_result
        printf 'STOCK_CONTROL_OBSERVATION: %s queue=%s visual=%s\n' "$name" "$queue_result" "$visual_result"
    done
    if [[ "${expected[fork]}" == UNVERIFIED || "${expected[stock]}" == UNVERIFIED ]]; then
        echo 'STOCK_CONTROL_UNVERIFIED: baseline or fork queue result insufficient'
        return 2
    fi
    if [[ "${expected[fork]}" != "${expected[stock]}" ]]; then
        for arm in stock fork; do
            name="$arm-b"
            bundle_measure "$name" "${imgs[$arm]}" "${seeds[$arm]}" ||
                { echo 'STOCK_CONTROL_UNVERIFIED: reverse-order isolation failed'; return 2; }
            printf 'STOCK_CONTROL_OBSERVATION: %s queue=%s visual=%s\n' "$name" "$queue_result" "$visual_result"
            [[ "$queue_result" == "${expected[$arm]}" ]] ||
                { echo 'STOCK_CONTROL_UNVERIFIED: difference did not replicate in reverse order'; return 2; }
        done
    fi
    printf 'STOCK_CONTROL_RESULT: stock=%s fork=%s (bundle comparison only)\n' \
        "${expected[stock]}" "${expected[fork]}"
}
