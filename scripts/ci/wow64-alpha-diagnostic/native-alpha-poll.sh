#!/usr/bin/env bash
# Explicit follow-up to the archived native PE64 plain control, not primary alpha.
layered_poll_fail() { printf 'NATIVE_PE64_ALPHA_UNVERIFIED arm=%s reason=%s\n' "${alpha_arm:-setup}" "$1"; return 2; }

layered_poll_trial() {
    local mode=$1
    local before after row id0 id1 seq0 seq1 tick0 tick1 first0 first1 sample i host_row native_row prev=''
    local stdout="$logs/layered-$mode-win32.log" wire="$logs/layered-$mode-native.log"
    clear_plain_capture || { layered_poll_fail capture-reset; return 2; }
    : >"$stdout"
    : >"$wire"
    WINEDEBUG=-all,+waylanddrv WAYLAND_DEBUG=client timeout --kill-after=2s 15s \
      env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET -u GH_TOKEN -u GITHUB_TOKEN \
      "$install/bin/wine" "$exe" "--layered-$mode-pe64-poll" >"$stdout" 2>"$wire" &
    target=$!
    before=''
    for ((i=0; i<40; i++)); do
        kill -0 "$target" 2>/dev/null || break
        if before=$(python3 "$d/poll-witness.py" "$stdout" "$wire" "$mode"); then break; fi
        sleep 0.15
    done
    [[ -n "$before" ]] || { layered_poll_fail layered-api-backend-or-live-surface; return 2; }
    printf 'NATIVE_PE64_ALPHA_STAGE arm=%s step=layered-path-ready\n' "$mode"
    read -r id0 seq0 tick0 first0 <<< "$before"
    for sample in 1 2; do
        kill -0 "$target" 2>/dev/null &&
          capture "$logs/layered-$mode-host-$sample.ppm" &&
          native_capture "layered-$mode-native-$sample" ||
            { layered_poll_fail capture-incomplete; return 2; }
        after=''
        for ((i=0; i<15; i++)); do
            kill -0 "$target" 2>/dev/null || break
            if row=$(python3 "$d/poll-witness.py" "$stdout" "$wire" "$mode"); then
                read -r id1 seq1 tick1 first1 <<< "$row"
                [[ "$id0" == "$id1" && "$first0" == "$first1" ]] ||
                    { layered_poll_fail changed-surface-or-epoch; return 2; }
                if (( seq1 > seq0 && tick1 > tick0 )); then after=$row; break; fi
            fi
            sleep 0.1
        done
        [[ -n "$after" ]] && kill -0 "$target" 2>/dev/null ||
            { layered_poll_fail no-post-capture-dispatch; return 2; }
        host_row=$(python3 "$d/layered-compare.py" "$mode" "$logs/layered-$mode-host-$sample.ppm") &&
          native_row=$(python3 "$d/layered-compare.py" "$mode" "$logs/layered-$mode-native-$sample.ppm") ||
            { layered_poll_fail unreadable-or-unidentified-capture; return 2; }
        printf 'NATIVE_PE64_ALPHA_CAPTURE arm=%s pair=%s path=host value=%s\n' "$mode" "$sample" "$host_row"
        printf 'NATIVE_PE64_ALPHA_CAPTURE arm=%s pair=%s path=native value=%s\n' "$mode" "$sample" "$native_row"
        [[ "$host_row" == "$native_row" && ( -z "$prev" || "$host_row" == "$prev" ) ]] ||
            { layered_poll_fail captures-disagree; return 2; }
        prev=$host_row seq0=$seq1 tick0=$tick1
    done
    width_stop_fixture "layered-$mode-poll-complete" || { layered_poll_fail prefix-drain; return 2; }
    layered_trial_result=$prev
}

native_alpha_measure() {
    local layered_trial_result='' alpha_arm=plain
    printf '%s\n' 'NATIVE_PE64_ALPHA_STAGE arm=plain step=started'
    plain_poll_measure >"$logs/alpha-plain-baseline.log" &&
      grep -Fxq 'PLAIN_POLL_OBSERVATION queue=OWN_WINDOW_DISPATCH pixels=VISIBLE alpha=UNVERIFIED' \
          "$logs/alpha-plain-baseline.log" ||
        { layered_poll_fail plain-opaque-baseline; return 2; }
    printf '%s\n' 'NATIVE_PE64_ALPHA_STAGE arm=plain step=visible'
    alpha_arm=opaque
    printf '%s\n' 'NATIVE_PE64_ALPHA_STAGE arm=opaque step=started'
    layered_poll_trial opaque || return 2
    [[ "$layered_trial_result" == "MATCH shadow=REJECTED" ]] || { layered_poll_fail fully-opaque-ulw-baseline; return 2; }
    alpha_arm=alpha
    printf '%s\n' 'NATIVE_PE64_ALPHA_STAGE arm=alpha step=started'
    layered_poll_trial alpha || return 2
    case "$layered_trial_result" in
        "MATCH shadow=REJECTED")
            printf '%s\n' 'NATIVE_PE64_ALPHA_VERIFIED plain=VISIBLE opaque_ulw=MATCH alpha=THREE_BANDS_MATCH'
            return 0;;
        *)
            if [[ "$layered_trial_result" =~ ^MISMATCH\ ([01]{3})\ [a-f0-9]{64}\ shadow=REJECTED$ ]] &&
               [[ "${BASH_REMATCH[1]}" != 000 ]]; then
                printf 'NATIVE_PE64_ALPHA_MISMATCH plain=VISIBLE opaque_ulw=MATCH bands=%s\n' "${BASH_REMATCH[1]}"
                return 1
            fi
            layered_poll_fail unrecognized-measurement;;
    esac
}
