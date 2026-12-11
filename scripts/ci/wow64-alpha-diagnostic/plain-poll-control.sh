#!/usr/bin/env bash
# Sourced only by the #47 native plain PE32 opt-in. No alpha or input verdict.
plain_poll_failure() { printf 'PLAIN_POLL_UNVERIFIED reason=%s\n' "$1"; return 2; }

plain_poll_scope() {
    [[ "${GITHUB_EVENT_NAME:-}" == pull_request && "${GITHUB_REPOSITORY:-}" == CaskPort/wine &&
       "${GITHUB_HEAD_REF:-}" == dot/wow64-alpha-diagnostic &&
       "${GITHUB_BASE_REF:-}" == develop && "${GITHUB_RUN_ATTEMPT:-}" == 1 &&
       -n "${RUNNER_TEMP:-}" && "$install" == "$(realpath -- "$RUNNER_TEMP")/alpha-install" &&
       "$logs" == "$(realpath -- "$RUNNER_TEMP")"/alpha-plain-private.* && ! -e "$logs" ]] || return 2
    jq -e '
      .number == 47 and (.pull_request |
        .draft and .head.ref == "dot/wow64-alpha-diagnostic" and
        .base.ref == "develop" and .head.repo.full_name == "CaskPort/wine")
    ' "${GITHUB_EVENT_PATH:?}" >/dev/null || return 2
    local proof="$RUNNER_TEMP/alpha-logs" seal boot meta sums inner f
    seal="$proof/verified-artifact.txt" boot="$proof/verified-boot.txt"
    meta="$proof/BUILD-INFO.txt" sums="$proof/SHA256SUMS"
    for f in "$seal" "$boot" "$meta" "$sums"; do
        [[ -f "$f" && ! -L "$f" ]] || return 2
    done
    # The future caller must independently verify the exact archived build
    # and small PE32/PE32 boot artifact. Missing/mismatched seal forbids run;
    # never generate this proof from start-up success or build a substitute.
    [[ $(wc -l <"$sums") == 1 ]] || return 2
    inner=$(sed -En 's/^([0-9a-f]{64})  wine-wow64[.]tar[.]zst$/\1/p' "$sums")
    [[ "$inner" == 1a1c112278e2220ae690c593d565116d45ebe47820bac3c813af48c4ceb85dfb ]] || return 2
    grep -Fxq 'source_sha=d2e847c11ee9ff96227039878e657c772cdbdff1' "$meta" || return 2
    grep -Fxq 'run_id=48449327430' "$meta" || return 2
    cmp -s "$boot" <(printf '%s\n' 'source_run=48449327430' \
        'source_merge=d2e847c11ee9ff96227039878e657c772cdbdff1' \
        'candidate_artifact=16358861828' 'boot_artifact=16357544574' \
        'boot_zip_sha256=05c592874842103ad8ce83abe65efc0acfdc6d6b72f9ed6707f04663ba0fe0e8' \
        "tested_sha256=$inner" 'PE32=PASS' 'PE64=PASS') || return 2
    grep -Fxq 'run=48449327430' "$seal" &&
        grep -Fxq 'head=0a337266eab4f0e8a10897b9e338d68cafc3a9c1' "$seal" &&
        grep -Fxq 'artifact=16358861828' "$seal" &&
        grep -Fxq 'digest=sha256:a0778120841cdd03c91869d33e9a6cd1c744aac78b0e2f6b8af42a35976f6c34' "$seal" &&
        [[ "$exe" == "$(realpath -- "$RUNNER_TEMP")/archive-alpha-pe32.exe" && -f "$exe" && ! -L "$exe" ]] &&
        i686-w64-mingw32-objdump -f "$exe" | grep -Eq 'file format pei-i386$'
}

plain_poll_measure() {
    local before after id0 id1 seq0 seq1 tick0 tick1 first0 first1 sample result prev='' i row
    local stdout="$logs/poll-win32.log" wire="$logs/poll-native.log"
    ulimit -c 0 || { plain_poll_failure private-host-control; return 2; }
    # Known independent capture positive on both readback paths, then the
    # already-proven backdrop barrier. Do not substitute an X11 Wine window.
    python3 "$d/wayland_pixels.py" stock "$logs/stock-host.ppm" >/dev/null &&
        python3 "$d/wayland_pixels.py" stock "$logs/stock-native.ppm" >/dev/null &&
        width_stop_fixture plain-poll-prefix &&
        clear_plain_capture || { plain_poll_failure capture-preflight; return 2; }
    : >"$stdout"
    : >"$wire"
    WINEDEBUG=-all,+waylanddrv WAYLAND_DEBUG=client timeout --kill-after=2s 15s \
      env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET -u GH_TOKEN -u GITHUB_TOKEN \
      "$install/bin/wine" "$exe" --plain-framed-pe32-poll >"$stdout" 2>"$wire" &
    target=$!
    before=''
    for ((i=0; i<40; i++)); do
        kill -0 "$target" 2>/dev/null || break
        if before=$(python3 "$d/poll-witness.py" "$stdout" "$wire"); then break; fi
        sleep 0.15
    done
    [[ -n "$before" ]] || { plain_poll_failure no-live-queue-and-surface; return 2; }
    read -r id0 seq0 tick0 first0 <<< "$before"
    for sample in 1 2; do
        kill -0 "$target" 2>/dev/null &&
          capture "$logs/poll-host-$sample.ppm" &&
          native_capture "poll-native-$sample" ||
            { plain_poll_failure capture-incomplete; return 2; }
        after=''
        for ((i=0; i<15; i++)); do
            kill -0 "$target" 2>/dev/null || break
            if row=$(python3 "$d/poll-witness.py" "$stdout" "$wire"); then
                read -r id1 seq1 tick1 first1 <<< "$row"
                [[ "$id0" == "$id1" && "$first0" == "$first1" ]] ||
                    { plain_poll_failure changed-surface-or-epoch; return 2; }
                if (( seq1 > seq0 && tick1 > tick0 )); then after=$row; break; fi
            fi
            sleep 0.1
        done
        [[ -n "$after" ]] && kill -0 "$target" 2>/dev/null ||
            { plain_poll_failure no-post-capture-dispatch; return 2; }
        result=$(width_read_markers "poll-host-$sample")
        [[ ( "$result" == VISIBLE || "$result" == MARKERS_ABSENT ) &&
           "$result" == "$(width_read_markers "poll-native-$sample")" ]] ||
            { plain_poll_failure inconsistent-opaque-captures; return 2; }
        [[ -z "$prev" || "$result" == "$prev" ]] ||
            { plain_poll_failure samples-disagree; return 2; }
        prev=$result seq0=$seq1 tick0=$tick1
    done
    width_stop_fixture plain-poll-complete || { plain_poll_failure prefix-drain; return 2; }
    printf 'PLAIN_POLL_OBSERVATION queue=OWN_WINDOW_DISPATCH pixels=%s alpha=UNVERIFIED\n' "$prev"
}
