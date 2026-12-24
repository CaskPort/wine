#!/bin/bash
# PID 1, no NIC, no external filesystem mounts. All paths are disposable guest files.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export LC_ALL=C
finish()
{
    rc=$?
    set +e
    printf 'GUEST_EXIT=%s\n' "$rc"
    sync
    # Direct guest-local reboot(POWER_OFF), no dependency on a running systemd.
    python3 -c 'import ctypes; c=ctypes.CDLL(None,use_errno=True); c.reboot(0x4321fedc)'
    sleep 5
}
trap finish EXIT
mountpoint -q /proc || mount -t proc proc /proc
mountpoint -q /sys || mount -t sysfs sys /sys
mountpoint -q /dev || mount -t devtmpfs devtmpfs /dev
mkdir -p /dev/shm /dev/pts /run /tmp
mountpoint -q /dev/shm || mount -t tmpfs -o mode=1777 tmpfs /dev/shm
mountpoint -q /dev/pts || mount -t devpts devpts /dev/pts
mountpoint -q /run || mount -t tmpfs tmpfs /run
chmod 1777 /tmp
uname -r
[[ "$(uname -r)" == "$(cat /kernel-version)" ]]
test "$(ls /sys/class/net | tr '\n' ' ')" = 'lo '
modprobe snd_seq
test -c /dev/snd/seq
stat -c 'ALSA device %n type=%F major=%t minor=%T' /dev/snd/seq
# Guest-only permission for the dedicated test user. No host device is passed through.
chown 65534:65534 /dev/snd/seq
chmod 0600 /dev/snd/seq
mkdir -p /results /test/home
chown -R 65534:65534 /results /test
(cd /install68 && sha256sum -c /test/wine-source-bytes.sha256) | tee /results/wine-bytes.txt
cd /test
export HOME=/test/home RUNNER_ENVIRONMENT=github-hosted
setpriv --reuid=65534 --regid=65534 --clear-groups ./native | tee /results/native.log
grep -Fx NATIVE_ALSA_CC_PASS /results/native.log
setpriv --reuid=65534 --regid=65534 --clear-groups ./peer check
setpriv --reuid=65534 --regid=65534 --clear-groups xvfb-run -a \
    -s "-screen 0 640x480x24 -nolisten tcp" python3 -u run.py /install68 /results | tee /results/gate.txt
cat /results/matrix.json
grep -Fx MIDI_GATE_PASS /results/gate.txt
