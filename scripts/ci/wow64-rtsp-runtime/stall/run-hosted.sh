#!/usr/bin/env bash
# One diagnostic using the caller's already verified Wine archive.
set -euo pipefail
phase=arguments
finished=no
unverified() { finished=yes; printf 'RTSP_STALL_UNVERIFIED phase=%s reason=%s\n' "$phase" "$1"; exit 2; }
trap 'rc=$?; if (( rc != 0 )) && [[ $finished == no ]]; then
    printf "RTSP_STALL_UNVERIFIED phase=%s reason=unexpected-exit\n" "$phase"; exit 2
fi' EXIT
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted &&
   ${GITHUB_REPOSITORY:-} == CaskPort/wine && ${RUNNER_OS:-} == Linux &&
   ${RUNNER_ARCH:-} == X64 && $# == 2 && ( $2 == startup || $2 == stall ) ]] || unverified hosted-scope
[[ -n ${RUNNER_TEMP:-} ]] || unverified runner-temp
root=$(realpath -- "$RUNNER_TEMP")
work=$(realpath -- "$1")
[[ $work == "$root/rtsp-runtime."* && -d "$work/install" && -O "$work" ]] ||
    unverified unexpected-archive-root
src=$(cd -- "$(dirname -- "$0")" && pwd)
mode=$2
. /etc/os-release
[[ "${ID:-}:${VERSION_ID:-}" == ubuntu:24.04 ]] || unverified runner-release
uid=$(id -u) gid=$(id -g)
[[ "$uid" =~ ^[1-9][0-9]*$ && "$gid" =~ ^[1-9][0-9]*$ ]] || unverified runner-identity
for p in /usr/bin/{env,bash,unshare,setpriv,python3,ffmpeg,xvfb-run,x86_64-w64-mingw32-gcc,sudo,timeout}; do
    [[ -x "$p" ]] || unverified missing-host-tool
done

PATH=/usr/bin:/usr/sbin:/bin:/sbin
command -v ip >/dev/null || unverified missing-iproute

phase=compile-pe64-probe
bin="$work/$mode"
mkdir -m 700 "$bin" "$bin/home" "$bin/tmp"
if [[ "$mode" == stall ]]; then
    header="$work/install/include/wine/windows/mfmediaengine.h"
    [[ -s "$header" && "$(realpath -- "$header")" == "$work/install/"* ]] ||
        unverified missing-exact-mediaengine-header
    cp -- "$header" "$bin/mfmediaengine.h"
    printf 'RTSP_STALL_HEADER_SHA256 %s\n' "$(sha256sum "$bin/mfmediaengine.h" | cut -d ' ' -f 1)"
    ulimit -c 0
    timeout --kill-after=2s 12s /usr/bin/x86_64-w64-mingw32-gcc \
        -I"$bin" -D_WIN32_WINNT=0x0a00 -std=c11 -O2 -Wall -Wextra -Werror \
        "$src/../probe.c" -o "$bin/probe.exe" -lmfplat -lmfuuid -lole32 -loleaut32 -luuid \
        >"$bin/compiler.raw" 2>&1 || unverified guest-probe-compile
fi

run_isolated()
{
    local seconds=$1 fault=$2
    # Separate namespace per case; the only root work is setting up lo and
    # affirming the interface/routing allowlist. PID namespace destroys any
    # remaining Xvfb, Wine or decoder descendants if the watchdog fires.
    timeout --kill-after=3s "${seconds}s" /usr/bin/sudo -n -- /usr/bin/env -i PATH=/usr/bin:/usr/sbin:/bin:/sbin \
      /usr/bin/unshare --net --pid --fork --kill-child=SIGKILL --mount-proc -- /usr/bin/bash -eu -c '
        outer=$1; uid=$2; gid=$3; root=$4; bin=$5; src=$6; install=$7; fault=$8
        [[ $(readlink /proc/self/ns/net) != "$outer" ]]
        ip link set lo up
        [[ $(ip -o link show | cut -d " " -f 2) == lo: ]]
        [[ -z $(ip -4 route show table main) && -z $(ip -6 route show table main) ]]
        ip -4 route get 127.0.0.1 | grep -Eq "^local 127\.0\.0\.1 dev lo([[:space:]]|$)"
        export LC_ALL=C.UTF-8 HOME="$bin/home" TMPDIR="$bin/tmp" RUNNER_TEMP="$root"
        export GITHUB_ACTIONS=true RUNNER_ENVIRONMENT=github-hosted PYTHONDONTWRITEBYTECODE=1
        export NO_PROXY=127.0.0.1 no_proxy=127.0.0.1
        export GST_REGISTRY="$bin/gst-registry" XDG_CACHE_HOME="$bin/home/cache"
        if [[ "$fault" == startup ]]; then
            args=(/usr/bin/bash "$src/../run.sh" "$install")
        else
            args=(/usr/bin/python3 "$src/host_stall.py" --fault "$fault" --evidence "$bin/$fault.json")
            if [[ "$fault" == none ]]; then args+=(--guest-install "$install" --guest-probe "$bin/probe.exe"); fi
        fi
        exec /usr/bin/setpriv --reuid "$uid" --regid "$gid" --clear-groups --bounding-set=-all \
          --inh-caps=-all --ambient-caps=-all --no-new-privs /usr/bin/bash -eu -c '\''
            [[ $EUID != 0 && -z ${GH_TOKEN+x} && -z ${GITHUB_TOKEN+x} ]]
            grep -Eq "^CapEff:[[:space:]]+0+$" /proc/self/status
            grep -Eq "^CapBnd:[[:space:]]+0+$" /proc/self/status
            grep -Eq "^NoNewPrivs:[[:space:]]+1$" /proc/self/status
            printf "RTSP_STALL_ISOLATION loopback-only non-root credential-empty\n"
            # Keep this non-root shell as namespace init; Python remains a
            # child, so its kernel watchdog is not subject to PID 1 defaults.
            "$@"
          '\'' _ "${args[@]}"
      ' _ "$(readlink /proc/self/ns/net)" "$uid" "$gid" "$root" "$bin" "$src" "$work/install" "$fault"
}

project()
{
    /usr/bin/python3 "$src/project-result.py" "$bin/$1.json" "$1"
}

if [[ "$mode" == startup ]]; then
    phase=startup
    rc=0
    run_isolated 240 startup >"$bin/startup.raw" 2>&1 || rc=$?
    grep -Fxq 'RTSP_STALL_ISOLATION loopback-only non-root credential-empty' "$bin/startup.raw" ||
        unverified namespace-gate
    printf 'RTSP_RUNTIME_ISOLATION mode=startup loopback-only=yes non-root=yes credential-empty=yes
'
    awk '/^RTSP_(FIXTURE( mode=|_FAIL|_UNVERIFIED)|HOST_(PASS|FAIL|UNVERIFIED):)/ &&
         length <= 180 && ++n <= 8' "$bin/startup.raw"
    case "$rc" in
        0) grep -Fxq 'RTSP_HOST_PASS: verified finite control and active live decoded frames' \
                "$bin/startup.raw" || unverified no-startup-witness;;
        1) grep -Eq '^RTSP_HOST_FAIL: (finite control changed|live playback observed; startup parity differs)$' \
                "$bin/startup.raw" || unverified no-semantic-startup-failure;;
        *) unverified startup-inconclusive;;
    esac
    finished=yes
    exit "$rc"
fi

for mode in leaky no-resume none; do
    phase="$mode"
    seconds=27
    if [[ "$mode" == none ]]; then seconds=116; fi
    rc=0
    run_isolated "$seconds" "$mode" >"$bin/$mode.raw" 2>&1 || rc=$?
    grep -Fxq 'RTSP_STALL_ISOLATION loopback-only non-root credential-empty' "$bin/$mode.raw" ||
        unverified namespace-gate
    printf 'RTSP_STALL_ISOLATION mode=%s loopback-only=yes non-root=yes credential-empty=yes\n' "$mode"
    project "$mode" || unverified no-sanitized-witness
    (( rc == 0 )) || unverified fixture-verdict-or-timeout
done
finished=yes
printf 'RTSP_STALL_PASS same-flow=yes decoded-after-rtp=yes\n'
