#!/usr/bin/env bash
set -euo pipefail
[[ "${RUNNER_ENVIRONMENT:-}" == github-hosted && "${GITHUB_REPOSITORY:-}" == CaskPort/wine &&
   "${GITHUB_REF_NAME:-}" == dot/diag-wine68-midi-loopback && "${GITHUB_RUN_ATTEMPT:-}" == 1 ]]
export LC_ALL=C
results=$1
mkdir -p "$results"
log="$results/seq-module.txt"
exec > >(tee "$log") 2>&1
kernel=$(uname -r)
printf 'kernel=%s\n' "$kernel"
if [[ -c /dev/snd/seq ]]; then
    echo 'ALSA sequencer character device already exists'
    exit 0
fi
modprobe=$(command -v modprobe || :)
if [[ -z $modprobe ]]; then
    for p in /usr/sbin/modprobe /sbin/modprobe; do
        if [[ -x "$p" ]]; then modprobe=$p; break; fi
    done
fi
if [[ -z $modprobe || ! -x $modprobe ]]; then
    echo 'modprobe binary unavailable'
    exit 0
fi
printf 'modprobe=%s\n' "$modprobe"
attempt() {
    local rc=0
    sudo -n "$modprobe" snd_seq > "$results/seq-modprobe-last.txt" 2>&1 || rc=$?
    cat "$results/seq-modprobe-last.txt"
    printf 'modprobe_exit=%s\n' "$rc"
    if command -v udevadm >/dev/null; then udevadm settle --timeout=5 || :; fi
    return "$rc"
}
rc=0
attempt || rc=$?
if [[ -c /dev/snd/seq || $rc == 0 ]]; then
    [[ -c /dev/snd/seq ]] && echo 'ALSA sequencer character device now exists' ||
        echo 'module load succeeded but sequencer character device absent'
    exit 0
fi
if ! grep -F "Module snd_seq not found in directory /lib/modules/$kernel" "$results/seq-modprobe-last.txt" &&
   ! grep -F "Module snd_seq not found in directory /usr/lib/modules/$kernel" "$results/seq-modprobe-last.txt"; then
    echo 'module failure is not a missing-module result; no package installation attempted'
    exit 0
fi
# Only the matching official kernel ABI package is eligible; never update the
# rolling kernel or install a package that lacks the actual sequencer module.
[[ "$kernel" =~ ^[0-9][A-Za-z0-9.+_-]*$ ]] || exit 0
package="linux-modules-extra-$kernel"
version=$(apt-cache policy "$package" | awk '/Candidate:/ {print $2; exit}' || :)
printf 'exact_package=%s candidate=%s\n' "$package" "$version"
if [[ -z $version || $version == '(none)' ]]; then
    echo 'no matching extra modules package in configured official repositories'
    exit 0
fi
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
(
    cd "$tmp"
    if ! apt-get download "$package=$version"; then echo 'exact package download failed'; exit 0; fi
    shopt -s nullglob
    debs=(*.deb)
    if [[ ${#debs[@]} != 1 ]]; then echo 'unexpected package count'; exit 0; fi
    deb=${debs[0]}
    if [[ "$(dpkg-deb -f "$deb" Package)" != "$package" ||
          "$(dpkg-deb -f "$deb" Version)" != "$version" ||
          "$(dpkg-deb -f "$deb" Architecture)" != "$(dpkg --print-architecture)" ]]; then
        echo 'exact package provenance mismatch'
        exit 0
    fi
    if ! dpkg-deb --contents "$deb" > "$tmp/contents.txt"; then
        echo 'cannot list matching module package'
        exit 0
    fi
    if ! grep -F "/lib/modules/$kernel/" "$tmp/contents.txt" |
         grep -E '/snd-seq\.ko(\.(xz|zst|gz))?$' > "$tmp/module.txt"; then
        echo 'exact package does not contain snd-seq.ko'
        exit 0
    fi
    cat "$tmp/module.txt"
    # A verified exact version from the runner's signed apt repositories only.
    if sudo -n apt-get install -y --no-install-recommends "$package=$version"; then
        attempt || :
    else
        echo 'exact module package installation failed'
    fi
)
[[ -c /dev/snd/seq ]] && echo 'ALSA sequencer character device exists' ||
    echo 'ALSA sequencer character device remains absent'
exit 0
