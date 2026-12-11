#!/usr/bin/env bash
# Hosted verification only. Supply the verified and extracted Wine build.
set -euo pipefail
unverified() { printf 'RTSP_HOST_UNVERIFIED: %s\n' "$*" >&2; exit 2; }
[[ $# == 1 ]] || unverified 'expected one verified Wine install'
test "${GITHUB_ACTIONS:-}" = true && test "${RUNNER_ENVIRONMENT:-}" = github-hosted ||
    unverified 'GitHub-hosted runner required'
[[ -n "${RUNNER_TEMP:-}" && -d "$RUNNER_TEMP" ]] || unverified 'runner temp unavailable'
root=$(realpath -- "$RUNNER_TEMP")
install=$(realpath -- "$1")
[[ "$install" == "$root/"* && -x "$install/bin/wine" && -x "$install/bin/wineserver" ]] ||
    unverified 'verified installed Wine payload not in runner temp'
d=$(cd -- "$(dirname -- "$0")" && pwd)
for tool in cc pkg-config x86_64-w64-mingw32-gcc ffmpeg xvfb-run timeout grep; do
    command -v "$tool" >/dev/null || unverified "missing tool: $tool"
done

work=$(mktemp -d "$root/cask-rtsp-smoke.XXXXXX")
server_pid=''
export WINEDEBUG=-all WINEDLLOVERRIDES='mscoree,mshtml='
unset WAYLAND_DISPLAY WAYLAND_SOCKET WINEARCH WINELOADER WINEPREFIX WINESERVER WINEDLLPATH
unset http_proxy https_proxy all_proxy HTTP_PROXY HTTPS_PROXY ALL_PROXY
export NO_PROXY=127.0.0.1 no_proxy=127.0.0.1
trap '
    if [[ -n "$server_pid" ]]; then kill "$server_pid" 2>/dev/null || :; wait "$server_pid" 2>/dev/null || :; fi
    if [[ -n "${WINEPREFIX:-}" ]]; then timeout --kill-after=1s 5s "$install/bin/wineserver" -k >/dev/null 2>&1 || :; fi
    rm -rf -- "$work"
' EXIT
ulimit -c 0

# Ubuntu Noble's MinGW v11 does not ship mfmediaengine.h. Use just the
# generated interface header from the exact Wine build; leave all other
# includes to the host cross toolchain (do not mix the complete SDK trees).
header="$install/include/wine/windows/mfmediaengine.h"
[[ -s "$header" ]] || unverified 'verified Wine did not ship the expected Media Engine header'
cp -- "$header" "$work/mfmediaengine.h"
if ! x86_64-w64-mingw32-gcc -I"$work" -D_WIN32_WINNT=0x0a00 -std=c11 -O2 -Wall -Wextra -Werror \
        "$d/probe.c" -o "$work/probe.exe" -lmfplat -lmfuuid -lole32 -loleaut32 -luuid; then
    unverified 'PE64 probe compile failed'
fi
gst_args=$(pkg-config --cflags --libs gstreamer-rtsp-server-1.0) ||
    unverified 'missing GStreamer RTSP development interface'
read -r -a gst_parts <<< "$gst_args"
if ! cc -std=c11 -O2 -Wall -Wextra -Werror "$d/rtsp-server.c" -o "$work/rtsp-server" "${gst_parts[@]}"; then
    unverified 'failed to prepare loopback fixture server'
fi
"$work/rtsp-server" >"$work/port" 2>"$work/server.log" &
server_pid=$!
port=''
for ((try=0; try<50; try++)); do
    kill -0 "$server_pid" 2>/dev/null || unverified 'synthetic GStreamer server exited'
    port=$(<"$work/port")
    if [[ "$port" =~ ^[1-9][0-9]{0,4}$ ]] && (( port <= 65535 )); then break; fi
    sleep 0.1
done
[[ "$port" =~ ^[1-9][0-9]{0,4}$ ]] && (( port <= 65535 )) || unverified 'no ephemeral loopback port'
url="rtsp://127.0.0.1:$port/live"
timeout --kill-after=2s 12s ffmpeg -nostdin -v error -rtsp_transport tcp \
    -i "$url" -map 0:v:0 -frames:v 2 -f framehash - </dev/null >"$work/host-framehash" ||
    unverified 'Linux control could not receive generated RTSP'
[[ $(grep -Ec '^0,[[:space:]]+[-0-9]+,[[:space:]]+[-0-9]+,' "$work/host-framehash") == 2 ]] ||
    unverified 'Linux control saw fewer than two decoded frames'
timeout --kill-after=2s 10s ffmpeg -nostdin -v error -f lavfi \
    -i testsrc2=size=160x96:rate=10 -t 8 -an -c:v libx264 -pix_fmt yuv420p \
    -movflags +faststart "$work/finite.mp4" ||
    unverified 'finite fixture generation failed'

run_case()
{
    local mode="$1" input="$2" rc=0 row expected projected="$work/$1-projection"
    export WINEPREFIX="$work/prefix-$mode"
    timeout --kill-after=4s 85s xvfb-run -a -s '-screen 0 800x600x24' bash -c '
        set -euo pipefail
        wine="$1"; probe="$2"; mode="$3"; source="$4"
        timeout --kill-after=2s 40s "$wine" wineboot -u || exit 2
        if [[ "$mode" == finite ]]; then
            source=$("$wine" winepath -w "$source") || exit 2
            source=${source%$'"'"'\r'"'"'}
        fi
        timeout --kill-after=2s 38s "$wine" "$probe" "$mode" "$source"
    ' _ "$install/bin/wine" "$work/probe.exe" "$mode" "$input" \
        >"$work/$mode.log" 2>&1 || rc=$?
    # Do not let an xvfb/loader/shell exit 1 masquerade as semantic red.
    tr -d '\r' <"$work/$mode.log" | grep -E \
        "^RTSP_FIXTURE( mode=$mode live=[01] startup_waiting=[0-9]+ advancing_frames=4|_(FAIL|UNVERIFIED) stage=[a-z-]+ hr=(0x[0-9a-f]+|0))$" \
        >"$projected" || :
    cat "$projected"
    timeout --kill-after=1s 5s "$install/bin/wineserver" -k >/dev/null 2>&1 || :
    timeout --kill-after=1s 5s "$install/bin/wineserver" -w >/dev/null 2>&1 ||
        unverified 'owned prefix did not stop'
    row=$(grep -Ec "^RTSP_FIXTURE mode=$mode " "$projected") || return 2
    [[ "$row" == 1 ]] || return 2
    if (( rc == 0 )); then
        expected='live=0 startup_waiting=[1-9][0-9]*'
        if [[ "$mode" == live ]]; then expected='live=1 startup_waiting=0'; fi
        grep -Eq "^RTSP_FIXTURE mode=$mode $expected advancing_frames=4$" "$projected" || return 2
    elif (( rc == 1 )); then
        grep -Exq 'RTSP_FIXTURE_FAIL stage=parity hr=(0x[0-9a-f]+|0)' "$projected" || return 2
    else
        return 2
    fi
    return "$rc"
}

finite_rc=0 live_rc=0
run_case finite "$work/finite.mp4" || finite_rc=$?
run_case live "$url" || live_rc=$?
if (( finite_rc == 2 || live_rc == 2 )); then unverified 'fixture/runtime did not produce a positive frame observation'; fi
if (( finite_rc != 0 )); then
    printf '%s\n' 'RTSP_HOST_FAIL: finite control changed' >&2
    exit 1
fi
if (( live_rc != 0 )); then
    printf '%s\n' 'RTSP_HOST_FAIL: live playback observed; startup parity differs' >&2
    exit 1
fi
printf '%s\n' 'RTSP_HOST_PASS: verified finite control and active live decoded frames'
