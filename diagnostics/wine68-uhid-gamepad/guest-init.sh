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
# mmdebstrap intentionally blanks /etc/machine-id for reproducibility; generate
# a new private, valid ID inside this one offline disposable guest.
machine_id="$(cat /proc/sys/kernel/random/uuid)"
machine_id="${machine_id//-/}"
[[ "$machine_id" =~ ^[0-9a-f]{32}$ && "$machine_id" != 00000000000000000000000000000000 ]]
printf '%s\n' "$machine_id" >/etc/machine-id
chmod 0644 /etc/machine-id
mkdir -p /var/lib/dbus
if [[ -L /var/lib/dbus/machine-id ]]; then
    [[ "$(readlink -f /var/lib/dbus/machine-id)" == /etc/machine-id ]]
else
    printf '%s\n' "$machine_id" >/var/lib/dbus/machine-id
    chmod 0644 /var/lib/dbus/machine-id
fi
cmp /etc/machine-id /var/lib/dbus/machine-id
unset machine_id
echo GUEST_MACHINE_ID_VALID
uname -r
[[ "$(uname -r)" == "$(cat /kernel-version)" ]]
test "$(ls /sys/class/net | tr '\n' ' ')" = 'lo '
modprobe uhid
modprobe hid_generic
test -c /dev/uhid
stat -c 'UHID device %n type=%F major=%t minor=%T' /dev/uhid
# Only the guest-root fixture supervises /dev/uhid and its exact synthetic hidraw.
# Wine PE processes run as the dedicated unprivileged UID.
export CASK_UHID_GUEST=1
mkdir -p /results /test/home
# Root executes only immutable observer files. Individual case directories
# are made writable to the Wine UID by the supervisor, never observer code.
chown -hR 0:0 /results /test
chmod 0755 /test /test/home
chmod 0555 /test/fixture /test/probe32.exe /test/probe64.exe
chmod 0444 /test/{run.py,peers.py,native.py,selector.py,wine-source-bytes.sha256}
{
    uname -a
    grep -m 1 '^vendor_id' /proc/cpuinfo
    grep -m 1 '^model name' /proc/cpuinfo
    grep -m 1 '^flags' /proc/cpuinfo
    printf 'kernel_tainted_before=%s\n' "$(cat /proc/sys/kernel/tainted)"
    grep -m 1 -q 'model name.*QEMU Virtual CPU' /proc/cpuinfo
    flags="$(awk '/^flags[[:space:]]*:/{sub(/^[^:]*:[[:space:]]*/, ""); print; exit}' /proc/cpuinfo)"
    for required in lm sse2 cx16 nx; do
        [[ " $flags " == *" $required "* ]]
    done
    # Source-defined qemu64 baseline has no leaf-7 SMAP/PKE. Verify actual
    # capabilities, never modify guest mitigation flags.
    for unexpected in smap pku ospke; do
        [[ " $flags " != *" $unexpected "* ]]
    done
    [[ "$(cat /proc/sys/kernel/tainted)" == 0 ]]
    echo QEMU64_CPU_CAPABILITIES_PASS
} | tee /results/cpu-capabilities.txt
# Preserve the existing host seal and only change permissions inside the offline
# guest. The seal's umask 077 and tarfile data filter leave archive directories
# private, which are copied by cp -a into /install68. The probe runs as UID 65534.
# Root owns all package objects; only the dedicated test group gets read/traverse.
# Never follow symlinks during ownership/mode changes or grant package write.
files=(bin/wine bin/wineserver lib/wine/x86_64-unix/winebus.so
       lib/wine/i386-windows/hid.dll lib/wine/x86_64-windows/hid.dll
       lib/wine/i386-windows/dinput.dll lib/wine/x86_64-windows/dinput.dll
       lib/wine/i386-windows/dinput8.dll lib/wine/x86_64-windows/dinput8.dll)
{
    echo 'BEFORE'
    for f in "${files[@]}"; do namei -l "/install68/$f"; done
    stat -c '%a %u:%g %n' /install68 /install68/bin /install68/bin/wine
} > /results/wine-access.txt
chown -hRP 0:65534 /install68
find -P /install68 -xdev -type d -exec chmod 0550 {} +
find -P /install68 -xdev -type f -exec chmod u=rX,g=rX,o= {} +
{
    echo 'AFTER'
    for f in "${files[@]}"; do namei -l "/install68/$f"; done
    stat -c '%a %u:%g %n' /install68 /install68/bin /install68/bin/wine
    bad="$(find -P /install68 -xdev \( -type d -o -type f \) ! -user root -print -quit)"
    test -z "$bad"
} >> /results/wine-access.txt
# Verify the same sealed loader and HID implementation bytes under the actual
# dedicated user, not root. Also fail if the test user can modify any package
# file or directory, or cannot traverse/read any package directory/file.
setpriv --reuid=65534 --regid=65534 --clear-groups bash -euo pipefail -c '
    test "$(id -u)" = 65534
    test -x /install68/bin/wine
    test -x /install68/bin/wineserver
    for f in "$@"; do
        test -r "/install68/$f"
        test ! -w "/install68/$f"
    done
    bad="$(find -P /install68 -xdev -type d ! -executable -print -quit)"
    test -z "$bad"
    bad="$(find -P /install68 -xdev -type f ! -readable -print -quit)"
    test -z "$bad"
    bad="$(find -P /install68 -xdev \( -type d -o -type f \) -writable -print -quit)"
    test -z "$bad"
    cd /install68
    sha256sum -c /test/wine-source-bytes.sha256
    echo WINE_READONLY_NONROOT_ACCESS_PASS
' bash "${files[@]}" | tee /results/wine-bytes.txt
df -Pm /test | tee /results/disk-before.txt
df -Pi /test | tee /results/inodes-before.txt
cd /test
export HOME=/test/home RUNNER_ENVIRONMENT=github-hosted
python3 -u native.py | tee /results/native.log
grep -Fx NATIVE_GAMEPAD_HIDRAW_EVDEV_PASS /results/native.log
# xvfb-run retains X authorization. Root supervisor copies the private guest
# cookie only to the dedicated child UID's fresh case; Wine never runs root.
xvfb-run -a -s "-screen 0 640x480x24 -nolisten tcp" python3 -u run.py /install68 /results | tee /results/gate.txt
cat /results/matrix.json
grep -Fx UHID_GAMEPAD_GATE_PASS /results/gate.txt
printf 'kernel_tainted_after=%s\n' "$(cat /proc/sys/kernel/tainted)"
[[ "$(cat /proc/sys/kernel/tainted)" == 0 ]]
echo GUEST_KERNEL_UNTAINTED_PASS
