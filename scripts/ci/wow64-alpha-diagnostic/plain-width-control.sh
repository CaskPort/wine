#!/usr/bin/env bash
# Sourced only by run-wayland.sh's optional 4-argument mode. This is not an alpha test.

width_fixture_committed() {
    # Match the synthetic fixture's title to its own xdg_toplevel/xdg_surface
    # and wl_surface, not an arbitrary Wine process's attach. Reset reused IDs.
    python3 - "$1" <<'PY'
from pathlib import Path
import re
import sys

xdg, top = {}, {}
surfaces, identities = {}, set()
for line in Path(sys.argv[1]).read_text(errors="replace").splitlines():
    m = re.search(r"xdg_wm_base@\d+\.get_xdg_surface\(new id (xdg_surface@\d+), (wl_surface@\d+)\)", line)
    if m:
        x, surface = m.groups()
        xdg[x] = surface
        surfaces[surface] = [False, False, False]
    m = re.search(r"(xdg_surface@\d+)\.get_toplevel\(new id (xdg_toplevel@\d+)\)", line)
    if m and m[1] in xdg:
        top[m[2]] = xdg[m[1]]
    m = re.search(r'(xdg_toplevel@\d+)\.set_title\("Cask plain opaque control"\)', line)
    if m and m[1] in top:
        identities.add(top[m[1]])
    m = re.search(r"(wl_surface@\d+)\.(attach|commit|enter|destroy)\(([^)]*)\)", line)
    if not m or m[1] not in surfaces:
        continue
    state = surfaces[m[1]]
    if m[2] == "attach":
        state[0] = m[3].startswith("wl_buffer@")
    elif m[2] == "commit":
        state[1] = state[0]
    elif m[2] == "enter" and m[3].startswith("wl_output@"):
        state[2] = True
    elif m[2] == "destroy":
        identities.discard(m[1])
        del surfaces[m[1]]
sys.exit(not (len(identities) == 1 and all(surfaces.get(next(iter(identities)), ()) or [False])))
PY
}

width_host_event() {
    printf 'host_epoch=%s %s %s\n' "$EPOCHREALTIME" "$1" "$2" >>"$logs/host-lifecycle.log"
}

width_stop_fixture() {
    local label="${1:-prefix-seed}" launcher_status=0
    if [[ -n "$target" ]] && kill -0 "$target" 2>/dev/null; then
        width_host_event "$label" "intentional-stop pid=$target"
        kill "$target" 2>/dev/null || true
    fi
    width_host_event "$label" "wineserver-drain-begin"
    timeout --kill-after=2s 8s "$install/bin/wineserver" -k || true
    timeout --kill-after=2s 8s "$install/bin/wineserver" -w || {
        width_host_event "$label" "wineserver-drain-failed"
        return 2
    }
    if [[ -n "$target" ]]; then
        ! kill -0 "$target" 2>/dev/null || return 2
        wait "$target" || launcher_status=$?
        width_host_event "$label" "launcher-reaped pid=$target status=$launcher_status"
    fi
    target=''
}

width_read_markers() {
    local name="$1"
    if python3 "$d/wayland_pixels.py" plain-opaque "$logs/$name.ppm" >"$logs/$name-pixels.log"; then
        printf 'VISIBLE\n'
    elif no_plain_markers "$name"; then
        printf 'MARKERS_ABSENT\n'
    else
        printf 'UNVERIFIED\n'
    fi
}

width_measure() {
    local name="$1" bits="$2" exe_for_arch="$3" sample host_result native_result prior='' result=UNVERIFIED
    local ready=false reason=commit-or-ready-timeout
    width_observed=UNVERIFIED
    # Same baseline prefix contents and absolute Wine prefix for every trial.
    rm -rf -- "$WINEPREFIX" && mkdir -m 700 -- "$WINEPREFIX" || return 3
    cp -a --reflink=auto -- "$width_seed/." "$WINEPREFIX/" || return 3
    clear_plain_capture || return 3
    # Launch directly; the async PID is the env/loader, not a shell function.
    WINEDEBUG=-all,+loaddll,+waylanddrv WAYLAND_DEBUG=client \
        env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET "$install/bin/wine" \
        "$exe_for_arch" --plain-framed-width-probe >"$logs/$name-win32.log" \
        2>"$logs/$name-native.log" &
    target=$!
    width_host_event "$name" "launcher-start pid=$target expected-bits=$bits"
    for _ in {1..40}; do
        width_host_event "$name" "ready-seek=$_"
        if ! kill -0 "$target" 2>/dev/null; then
            reason=launcher-exited-before-ready
            break
        fi
        if grep -Eq "^opaque-gdi=1 .*bits=$bits\$" <(tr -d '\r' <"$logs/$name-win32.log") &&
            grep -Fxq visible <(tr -d '\r' <"$logs/$name-win32.log") &&
            grep -Eiq '(winewayland\.drv|winewayland\.so|waylanddrv:.*wl_display=)' "$logs/$name-native.log" &&
            width_fixture_committed "$logs/$name-native.log"; then
            ready=true
            width_host_event "$name" "ready-poll=$_"
            break
        fi
        sleep 0.25
    done
    if [[ "$ready" == true ]]; then
        for sample in 1 2; do
            sleep 0.6
            width_host_event "$name" "capture-poll=$sample"
            reason=launcher-exited-before-capture
            kill -0 "$target" 2>/dev/null || break
            reason=fixture-surface-no-longer-committed
            width_fixture_committed "$logs/$name-native.log" || break
            reason=capture-unavailable
            capture "$logs/$name-host-$sample.ppm" || break
            native_capture "$name-compositor-$sample" || break
            reason=launcher-exited-during-capture
            kill -0 "$target" 2>/dev/null || break
            reason=fixture-surface-unmapped-during-capture
            width_fixture_committed "$logs/$name-native.log" || break
            host_result=$(width_read_markers "$name-host-$sample")
            native_result=$(width_read_markers "$name-compositor-$sample")
            printf '%s observation %s: host=%s native=%s\n' "$name" "$sample" "$host_result" "$native_result"
            reason=capture-paths-disagree-or-unavailable
            [[ "$host_result" == "$native_result" && "$host_result" != UNVERIFIED ]] || break
            if [[ "$sample" == 1 ]]; then
                prior=$host_result
            elif [[ "$host_result" == "$prior" ]]; then
                result=$host_result
                reason=two-agreeing-captures
            else
                reason=capture-polls-disagree
            fi
        done
    fi
    width_host_event "$name" "decision=$result reason=$reason"
    width_stop_fixture "$name" || return 3
    width_observed=$result
    printf '%s plain framed GDI: %s (%s)\n' "$name" "$result" "$reason"
    [[ "$result" != UNVERIFIED ]] || return 2
}

run_plain_width_pair() {
    local exe32="$1" exe64="$2" first=32 second=64 attempt="${GITHUB_RUN_ATTEMPT:-1}"
    local arch status width_seed width_observed
    local -A images=( [32]="$exe32" [64]="$exe64" ) results=()
    width_unverified() { printf 'PE_WIDTH_UNVERIFIED: %s\n' "$*"; return 2; }
    [[ -r "$exe32" && -r "$exe64" && "$exe32" != "$exe64" ]] ||
        { width_unverified "both hosted fixtures must exist"; return 2; }
    [[ "$attempt" =~ ^[1-9][0-9]{0,4}$ ]] ||
        { width_unverified "invalid runner attempt number"; return 2; }
    command -v weston-screenshooter >/dev/null && command -v convert >/dev/null &&
        python3 "$d/wayland_pixels.py" stock "$logs/stock-host.ppm" >/dev/null &&
        python3 "$d/wayland_pixels.py" stock "$logs/stock-native.ppm" >/dev/null ||
        { width_unverified "independent stock witness failed one or both capture paths"; return 2; }
    width_stop_fixture ||
        { width_unverified "cannot isolate the prepared Wine prefix"; return 2; }
    width_seed=$(mktemp -d "$XDG_RUNTIME_DIR/width-prefix.XXXXXX") ||
        { width_unverified "cannot create clean prefix template"; return 2; }
    cp -a --reflink=auto -- "$WINEPREFIX/." "$width_seed/" ||
        { width_unverified "cannot persist clean prefix template"; return 2; }
    if (( 10#$attempt % 2 == 0 )); then first=64; second=32; fi
    for arch in "$first" "$second"; do
        status=0
        width_measure "pe$arch-a" "$arch" "${images[$arch]}" || status=$?
        if (( status != 0 && status != 2 )); then
            width_unverified "PE$arch fixture cleanup or capture isolation failed; no fair pair"
            return 2
        fi
        results[$arch]=$width_observed
    done
    if [[ "${results[32]}" == UNVERIFIED || "${results[64]}" == UNVERIFIED ]]; then
        width_unverified "incomplete pair PE32=${results[32]} PE64=${results[64]} (individual evidence only)"
        return 2
    fi
    # Equal outcomes need no more launches. Any apparent width difference
    # must reproduce in reverse order in this very same Weston instance.
    if [[ "${results[32]}" == "${results[64]}" ]]; then
        printf 'PE_WIDTH_DIAGNOSTIC: PE32=%s PE64=%s order=%s,%s; no width split\n' \
            "${results[32]}" "${results[64]}" "$first" "$second"
        return 0
    fi
    for arch in "$second" "$first"; do
        width_measure "pe$arch-b" "$arch" "${images[$arch]}" ||
            { width_unverified "PE$arch reverse observation unavailable"; return 2; }
        [[ "$width_observed" == "${results[$arch]}" ]] ||
            { width_unverified "PE$arch observation changed in reverse order"; return 2; }
    done
    printf 'PE_WIDTH_DIAGNOSTIC: PE32=%s PE64=%s order=%s,%s,%s,%s; width split reproduced\n' \
        "${results[32]}" "${results[64]}" "$first" "$second" "$second" "$first"
}
