#!/usr/bin/env bash
# GitHub-hosted only. Normal alpha or explicitly isolated optional diagnostics.
set -euo pipefail
alpha_started=$SECONDS
if [[ $# != 3 && $# != 4 ]] && [[ $# != 5 || "$4" != --stock-vs-fork ]]; then
    echo "usage: $0 INSTALL PE32 LOG_DIR [PE64|--trace-pe32-queue|--stock-vs-fork STOCK_INSTALL|--plain-pe64-poll|--alpha-pe64-poll]" >&2
    exit 2
fi
install=$(realpath "$1")
exe=$(realpath "$2")
logs=$(realpath -m "$3")
d=$(dirname "$0")
if [[ $# == 4 && ( "$4" == --plain-pe64-poll || "$4" == --alpha-pe64-poll ) ]]; then
    # shellcheck source=scripts/ci/wow64-alpha-diagnostic/plain-poll-control.sh
    source "$d/plain-poll-control.sh"
    plain_poll_scope || { plain_poll_failure hosted-draft-or-archive-scope; exit 2; }
fi
mkdir -p "$logs"
unverified() { echo "NATIVE_WAYLAND_UNVERIFIED: $*" >&2; exit 2; }
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted && -n "${DISPLAY:-}" ]] ||
    unverified "requires an isolated Xvfb on a GitHub-hosted runner"
for dep in weston xwininfo import python3; do
    command -v "$dep" >/dev/null || unverified "$dep unavailable"
done
export XDG_RUNTIME_DIR
XDG_RUNTIME_DIR=$(mktemp -d "$logs/runtime.XXXXXX")
export WAYLAND_DISPLAY=cask-alpha-native WINEPREFIX
WINEPREFIX=$(mktemp -d "$logs/prefix.XXXXXX")
unset WINEARCH WINEDLLPATH WINELOADER WINESERVER
unset WINE_LAYERED_OVERLAY_ALPHA WINE_LAYERED_OVERLAY_SHAPE
unset PROTON_LAYERED_OVERLAY_ALPHA PROTON_LAYERED_OVERLAY_SHAPE
export WINEDLLOVERRIDES='mscoree,mshtml='
target='' compositor=''
# shellcheck disable=SC2317 # Invoked by the EXIT trap.
cleanup() {
    timeout --kill-after=2s 8s "$install/bin/wineserver" -k >/dev/null 2>&1 || true
    if [[ -n "$target" ]]; then kill "$target" 2>/dev/null || true; fi
    if [[ -n "$compositor" ]]; then kill "$compositor" 2>/dev/null || true; fi
    rm -rf -- "$XDG_RUNTIME_DIR" "$WINEPREFIX"
}
trap cleanup EXIT

cat >"$logs/weston.ini" <<'EOF'
[core]
xwayland=false
idle-time=0

[shell]
background-color=0xff0000ff
panel-position=none
locking=false
EOF
: >"$logs/weston.log"
: >"$logs/weston-window.log"
# Debug capture is limited to this process's 0700 runtime directory and
# the dedicated Xvfb session; never enable it on a user's compositor.
env -u WAYLAND_DISPLAY -u WAYLAND_SOCKET weston --debug --backend=x11-backend.so \
    --shell=desktop-shell.so --config="$logs/weston.ini" --socket="$WAYLAND_DISPLAY" \
    --width=800 --height=600 --use-pixman --log="$logs/weston.log" >"$logs/weston-stdio.log" 2>&1 &
compositor=$!
width=800 height=600
weston_log="$logs/weston.log"
window_log="$logs/weston-window.log"
socket="$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
wid="" window_ready=0
for (( try=0; try<100; try++ )); do
  kill -0 "$compositor" 2>/dev/null || unverified "Weston exited (see Weston logs)"
  if [[ -z "$wid" ]]; then
    # Kiosk-shell windows do not promise a Weston-specific title. The X11
    # backend instead logs the output size and the decimal XID it created.
    wid=$(awk -v size="${width}x${height}," '
      $1 ~ /^\[[0-9:.]+\]$/ && $2 == "x11" && $3 == "output" && $4 == size &&
        $5 == "window" && $6 == "id" && $7 ~ /^[1-9][0-9]*$/ && NF == 7 {
          print $7
          exit
        }
    ' "$weston_log")
  fi
  window_ready=0
  if [[ -n "$wid" ]] &&
      LC_ALL=C timeout 1 xwininfo -id "$wid" >"$window_log" 2>&1 &&
      awk -v w="$width" -v h="$height" '
        $1 == "Width:" && $2 == w { width_ok = 1 }
        $1 == "Height:" && $2 == h { height_ok = 1 }
        $1 == "Map" && $2 == "State:" && $3 == "IsViewable" { mapped = 1 }
        END { exit !(width_ok && height_ok && mapped) }
      ' "$window_log"; then
    window_ready=1
  fi
  [[ -S "$socket" && "$window_ready" == 1 ]] && break
  sleep 0.2
done
[[ -S "$socket" ]] || unverified "Weston native Wayland socket not ready (see weston.log)"
[[ -n "$wid" ]] || unverified "Weston did not log an X11 output window id (see weston.log)"
[[ "$window_ready" == 1 ]] ||
  unverified "Weston X11 window $wid is not viewable at ${width}x${height} (see weston-window.log)"
printf 'READY: native Wayland socket and Weston X11 window %s (%sx%s)\n' "$wid" "$width" "$height"
host=$wid
if grep -Eiq 'xwayland.*(loaded|listening|pid)|Loading module.*xwayland' "$logs/weston.log"; then
    unverified "Weston unexpectedly loaded XWayland"
fi
# Captures the compositor's rendered X11 host output. Wine never sees that X
# display and is not a client of any X server. No desktop/physical user capture.
capture() { import -window "$host" -depth 8 "PPM:$1"; }
ready=false
for _ in {1..15}; do
    if capture "$logs/preflight.ppm" &&
        python3 "$d/wayland_pixels.py" preflight "$logs/preflight.ppm" >"$logs/preflight.log"; then
        ready=true
        break
    fi
    sleep 0.3
done
[[ "$ready" == true ]] || unverified "independent blue backdrop control failed"

# Compare host-window readback with Weston compositor-native screenshots.
# Ubuntu's existing weston package ships both native test clients, and
# ImageMagick is already used for host captures. No new dependencies.
native_capture() {
    local name="$1" dir
    local -a shots
    dir=$(mktemp -d "$XDG_RUNTIME_DIR/capture.XXXXXX") || return 2
    if ! (
        cd "$dir" || exit 2
        timeout --kill-after=1s 5s env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET \
            XDG_PICTURES_DIR="$dir" weston-screenshooter
    ) >"$logs/$name-screenshooter.log" 2>&1; then
        return 2
    fi
    shots=("$dir"/wayland-screenshot-*.png)
    [[ ${#shots[@]} == 1 && -s "${shots[0]}" ]] || return 2
    convert "${shots[0]}" -depth 8 "PPM:$logs/$name.ppm"
}

stock_client_witness() {
    local host_result=UNVERIFIED native_result=UNVERIFIED
    if ! command -v weston-image >/dev/null || ! command -v weston-screenshooter >/dev/null ||
        ! command -v convert >/dev/null; then
        echo 'Stock Wayland witness: UNVERIFIED (distro utility unavailable)'
        return
    fi
    if ! convert -size 140x120 xc:'#ff0000' xc:'#00ff00' +append "PNG24:$logs/stock-source.png"; then
        echo 'Stock Wayland witness: UNVERIFIED (could not generate synthetic image)'
        return
    fi
    WAYLAND_DEBUG=client env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET \
        weston-image "$logs/stock-source.png" >"$logs/stock-client.log" 2>&1 &
    target=$!
    for _ in {1..20}; do
        if grep -Eq 'wl_surface@[0-9]+\.attach\(wl_buffer@' "$logs/stock-client.log"; then break; fi
        kill -0 "$target" 2>/dev/null || break
        sleep 0.2
    done
    if grep -Eq 'wl_surface@[0-9]+\.attach\(wl_buffer@' "$logs/stock-client.log"; then
        if native_capture stock-native &&
            python3 "$d/wayland_pixels.py" stock "$logs/stock-native.ppm" >"$logs/stock-native-pixels.log"; then
            native_result=VISIBLE
        fi
        if capture "$logs/stock-host.ppm" &&
            python3 "$d/wayland_pixels.py" stock "$logs/stock-host.ppm" >"$logs/stock-host-pixels.log"; then
            host_result=VISIBLE
        fi
    fi
    kill "$target" 2>/dev/null || true
    wait "$target" || true
    target=''
    printf 'Stock Wayland witness: compositor=%s host-X11=%s\n' "$native_result" "$host_result"
}

stock_client_witness
wine_native() { env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET "$install/bin/wine" "$@"; }
WINEDEBUG=-all wine_native reg add 'HKCU\Software\Wine\Drivers' /v Graphics /d wayland /f \
    >"$logs/backend.log" 2>&1
WINEDEBUG=-all wine_native reg query 'HKCU\Software\Wine\Drivers' /v Graphics \
    >>"$logs/backend.log" 2>&1
grep -Eiq 'Graphics[[:space:]]+REG_SZ[[:space:]]+wayland' "$logs/backend.log" ||
    unverified "could not force native Wine Wayland graphics driver"

# Record whether the native host module resolves its shared libraries. This
# diagnostic is independent of whether either fixture maps a Wayland surface.
while IFS= read -r -d '' driver; do
    printf '=== %s ===\n' "$driver"
    ldd "$driver" || true
done < <(find "$install/lib" -type f -name 'winewayland.so' -print0) >"$logs/wayland-unix-libs.log"

# Use the same archive, prefix, Weston output and capture path for both
# controls. Run them in isolation so an older surface cannot satisfy a later
# fixture; only the original three-band probe can report an alpha pass.
opaque_control() {
    local name="$1" flag="$2" api="$3" oracle="${4:-$1-opaque}" rc=2 normalized
    WINEDEBUG=-all,+loaddll,+waylanddrv WAYLAND_DEBUG=client \
        env -u DISPLAY -u XAUTHORITY -u WAYLAND_SOCKET "$install/bin/wine" \
        "$exe" "$flag" >"$logs/$name-win32.log" 2>"$logs/$name-native.log" &
    target=$!
    for _ in {1..40}; do
        normalized=$(tr -d '\r' <"$logs/$name-win32.log")
        if grep -Eq "$api" <<<"$normalized" && grep -qx visible <<<"$normalized" &&
            grep -Eiq '(winewayland\.drv|winewayland\.so|waylanddrv:.*wl_display=)' "$logs/$name-native.log" &&
            grep -Eq 'wl_surface@[0-9]+\.attach\(wl_buffer@' "$logs/$name-native.log" &&
            grep -Eq 'wl_surface@[0-9]+\.commit\(' "$logs/$name-native.log" &&
            capture "$logs/$name.ppm"; then
            rc=0
            python3 "$d/wayland_pixels.py" "$oracle" "$logs/$name.ppm" >"$logs/$name-pixels.log" || rc=$?
            if (( rc == 0 )); then break; fi
        fi
        kill -0 "$target" 2>/dev/null || break
        sleep 0.3
    done
    # Read both plain variants directly from Weston too. These diagnostics
    # never substitute for the alpha oracle.
    if [[ "$name" == plain || "$name" == plain-framed ]] && command -v weston-screenshooter >/dev/null &&
        command -v convert >/dev/null; then
        if native_capture "$name-compositor" &&
            python3 "$d/wayland_pixels.py" "$oracle" "$logs/$name-compositor.ppm" >"$logs/$name-compositor-pixels.log"; then
            echo "Plain Wine compositor witness ($name): VISIBLE"
        else
            echo "Plain Wine compositor witness ($name): UNVERIFIED"
        fi
    fi
    kill "$target" 2>/dev/null || true
    timeout --kill-after=2s 8s "$install/bin/wineserver" -k || true
    if ! timeout --kill-after=2s 8s "$install/bin/wineserver" -w; then
        unverified "cannot isolate the Wine processes after $name control"
    fi
    wait "$target" || true
    target=''
    if [[ -f "$logs/$name-pixels.log" ]]; then cat "$logs/$name-pixels.log"; fi
    case "$rc" in
        0) echo "$name opaque control: PASS" ;;
        1) echo "$name opaque control: MISMATCH" ;;
        *) echo "$name opaque control: UNVERIFIED (see control logs)" ;;
    esac
    return "$rc"
}

# Both plain variants deliberately use identical marks and pixels. Require
# clear backdrop and absent marks before starting the second one, so a
# retained popup frame cannot satisfy the framed presentation witness.
no_plain_markers() {
    local name="$1" rc=0
    python3 "$d/wayland_pixels.py" preflight "$logs/$name.ppm" >/dev/null || return 2
    python3 "$d/wayland_pixels.py" plain-opaque "$logs/$name.ppm" >"$logs/$name.log" || rc=$?
    (( rc == 2 )) && grep -Fqx 'weston-client-markers=[]' "$logs/$name.log"
}

clear_plain_capture() {
    for _ in {1..12}; do
        if capture "$logs/between-plain.ppm" && no_plain_markers between-plain; then
            # Verify the same barrier on the independent route if available.
            if command -v weston-screenshooter >/dev/null && command -v convert >/dev/null; then
                native_capture between-plain-compositor && no_plain_markers between-plain-compositor
                return
            fi
            return 0
        fi
        sleep 0.25
    done
    return 2
}

# Queue trace stderr and unrecognized stdout must never enter the artifact.
# Keep one well-formed selected row only; an extra row invalidates the result.
queue_projection_row() {
    local line row='' n=0
    local correlated='^PE_QUEUE_CORRELATED: pid=[0-9a-f]{8} tid=[0-9a-f]{8} call=[1-9][0-9]{0,3} get_message\(flags=[0-9a-f]{8},win=0,internal=0\) -> (NO_SUCH_FILE|OBJECT_NAME_NOT_FOUND) LastError=2 client_call_ms=[0-9]{1,3} reply_to_marker_ms=[0-9]{1,3}\.[0-9]{3}$'
    local unavailable='^PE_QUEUE_UNVERIFIED: (requires the existing isolated hosted draft diagnostic|fixture PID/TID or call marker not correlated|GetMessage failed without replacing LastError sentinel|no unique immediate get_message reply matching LastError|private trace exceeded its input budget|no confirmed terminal fixture GetMessage witness|collector input or launch failed)$'
    while IFS= read -r line; do
        n=$((n+1))
        if (( n == 1 )) && [[ "$line" =~ $correlated || "$line" =~ $unavailable ]]; then row=$line; fi
    done
    [[ "$n" == 1 && -n "$row" ]] || return 2
    printf '%s\n' "$row"
}

if [[ $# == 5 ]]; then
    # shellcheck source=scripts/ci/wow64-alpha-diagnostic/plain-width-control.sh
    source "$d/plain-width-control.sh"
    # shellcheck source=scripts/ci/wow64-alpha-diagnostic/stock-vs-fork-control.sh
    source "$d/stock-vs-fork-control.sh"
    run_stock_fork_control "$(realpath -- "$5")"
    exit $?
fi

if [[ $# == 4 ]]; then
    # Both optional variants share this compositor. No layered fixture runs.
    # shellcheck source=scripts/ci/wow64-alpha-diagnostic/plain-width-control.sh
    source "$d/plain-width-control.sh"
    if [[ "$4" == --plain-pe64-poll ]]; then
        plain_poll_measure
        exit $?
    fi
    if [[ "$4" == --alpha-pe64-poll ]]; then
        # shellcheck source=scripts/ci/wow64-alpha-diagnostic/native-alpha-poll.sh
        source "$d/native-alpha-poll.sh"
        native_alpha_measure
        exit $?
    fi
    if [[ "$4" == --trace-pe32-queue ]]; then
        # No workflow enables this by default. Use only the verified pinned
        # install with a synthetic PE32 in the isolated hosted draft.
        diag_result="$logs/getmessage-sanitized.log"
        if ! ulimit -c 0 || ! width_stop_fixture; then
            echo 'PE_QUEUE_UNVERIFIED: cannot start clean private diagnostic' | tee "$diag_result"
            exit 2
        fi
        diag_row="$XDG_RUNTIME_DIR/getmessage-projection.txt"
        diag_rc=0
        timeout --kill-after=2s 18s python3 "$d/server-getmessage-diag.py" "$install" "$exe" \
            2>/dev/null | queue_projection_row >"$diag_row" || diag_rc=$?
        if (( diag_rc == 0 )) && grep -q '^PE_QUEUE_CORRELATED:' "$diag_row"; then
            tee "$diag_result" <"$diag_row"
            exit 0
        fi
        if (( diag_rc == 2 )) && grep -q '^PE_QUEUE_UNVERIFIED:' "$diag_row"; then
            tee "$diag_result" <"$diag_row"
        else
            echo 'PE_QUEUE_UNVERIFIED: collector timeout, exit or invalid projection' | tee "$diag_result"
        fi
        exit 2
    fi
    run_plain_width_pair "$exe" "$(realpath -- "$4")"
    exit $?
fi

controls_ok=true
opaque_control plain --plain '^opaque-gdi=1 .*bits=32$' || controls_ok=false
if clear_plain_capture; then
    opaque_control plain-framed --plain-framed '^opaque-gdi=1 .*bits=32$' plain-opaque || true
else
    echo 'plain-framed opaque control: UNVERIFIED (popup capture did not clear)'
fi
opaque_control layered --weston-opaque-layered '^ulw=1 .*bits=32$' || controls_ok=false

WINEDEBUG=-all,+loaddll,+waylanddrv WAYLAND_DEBUG=client \
    wine_native "$exe" --weston >"$logs/win32.log" 2>"$logs/wine-native.log" &
target=$!
for _ in {1..120}; do
    tr -d '\r' <"$logs/win32.log" >"$logs/win32-normalized.log"
    if grep -qx visible "$logs/win32-normalized.log"; then break; fi
    kill -0 "$target" 2>/dev/null || break
    sleep 0.25
done
if ! grep -Eq '^ulw=1 .*bits=32$' "$logs/win32-normalized.log" ||
    ! grep -qx visible "$logs/win32-normalized.log"; then
    rc=0
    if kill -0 "$target" 2>/dev/null; then
        echo 'Layered fixture did not emit both success markers before deadline'
        kill "$target" 2>/dev/null || true
    else
        wait "$target" || rc=$?
        echo "Layered fixture launcher exited (status=$rc)"
    fi
    grep -E 'PE32_(STAGE|FAILURE)' "$logs/wine-native.log" || true
    unverified "PE32 layered fixture did not reach ULW success and visibility; see fixture logs"
fi
if ! grep -Eiq '(winewayland\.drv|winewayland\.so|waylanddrv:.*wl_display=)' "$logs/wine-native.log" ||
    ! grep -Eq 'wl_surface@[0-9]+\.commit\(' "$logs/wine-native.log"; then
    unverified "Wine-native driver and compositor surface commitment not verified"
fi

rc=2
for _ in {1..15}; do
    rc=0
    if capture "$logs/composited.ppm"; then
        python3 "$d/wayland_pixels.py" verify "$logs/composited.ppm" >"$logs/pixels.log" || rc=$?
        if (( rc == 0 )); then break; fi
    else
        rc=2
    fi
    sleep 0.3
done
if [[ -f "$logs/pixels.log" ]]; then cat "$logs/pixels.log"; fi
if [[ "${CASK_RUN_SHM_PROBE:-}" == true ]]; then
    # Preserve the primary rc. Reserve at least 95 seconds of the existing
    # 4-minute watchdog: two <=10s Wine drains, <=37s debugger preparation/run,
    # and room for teardown. Never wait on a still-live launcher here.
    probe_result="$logs/shm-probe-result.log"
    if (( SECONDS - alpha_started >= 145 )); then
        echo 'SHM_PROBE_UNVERIFIED: ordinary diagnostics used the optional time budget' \
            >"$probe_result"
    else
        kill "$target" 2>/dev/null || true
        timeout --kill-after=2s 8s "$install/bin/wineserver" -k || true
        if timeout --kill-after=2s 8s "$install/bin/wineserver" -w &&
            ! kill -0 "$target" 2>/dev/null; then
            wait "$target" || true
            target=''
            probe_rc=0
            timeout --kill-after=2s 35s bash "$d/run-shm-probe.sh" "$install" "$exe" "$logs" \
                >"$probe_result" 2>&1 || probe_rc=$?
            if (( probe_rc != 0 )); then
                printf 'SHM_PROBE_UNVERIFIED: optional probe ended with status %s\n' "$probe_rc" \
                    >>"$probe_result"
            fi
        else
            echo 'SHM_PROBE_UNVERIFIED: could not isolate the prior synthetic fixture' \
                >"$probe_result"
        fi
    fi
fi
if (( rc == 0 )) && [[ "$controls_ok" != true ]]; then
    unverified "alpha samples matched but at least one opaque control was not verified"
fi
case "$rc" in
    0) echo NATIVE_WAYLAND_PER_PIXEL_ALPHA_PASS ;;
    1) echo NATIVE_WAYLAND_COMPOSITED_PIXELS_MISMATCH ;;
    *) echo NATIVE_WAYLAND_UNVERIFIED ;;
esac
exit "$rc"
