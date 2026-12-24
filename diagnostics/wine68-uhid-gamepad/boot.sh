#!/usr/bin/env bash
set -euo pipefail
[[ "$RUNNER_ENVIRONMENT" == github-hosted ]]
work="$1"
results="$2"
cd "$work"
accel=tcg
[[ ! -r /dev/kvm || ! -w /dev/kvm ]] || accel=kvm
# On QEMU 8.2.2 TCG, CPU max advertises SMAP but IRET stack access is
# misclassified as supervisor access (upstream QEMU #249 / 0bd385e7).
# Use the documented named baseline CPU model for this isolated test, not
# guest mitigation toggles. No implicit accelerator/model change.
cpu=qemu64
printf 'QEMU accelerator policy: %s\nCPU model: %s\n' "$accel" "$cpu" >"$results/qemu-policy.txt"
qemu-system-x86_64 --version >>"$results/qemu-policy.txt"
# The guest has NO NIC, host shared folders, ALSA device passthrough, or arbitrary host commands.
# Kernel/initial ramdisk are signed-archive-derived, and root is one disposable disk.
set +e
timeout --kill-after=15s 22m qemu-system-x86_64 \
    -machine "q35,accel=$accel" -cpu "$cpu" -smp 2 -m 4096 \
    -nodefaults -display none -monitor none -serial stdio -nic none -no-reboot \
    -drive file=guest.img,if=virtio,format=raw,cache=none \
    -kernel kernel -initrd initrd \
    -append 'root=/dev/vda rw console=ttyS0 init=/guest-init.sh panic=1' \
    2>&1 | tee "$results/guest-console.log"
rc=${PIPESTATUS[0]}
set -e
printf '%s\n' "$rc" >"$results/qemu-exit.txt"
# Recover only the guest's test logs, never its whole filesystem.
mkdir "$results/guest"
debugfs -R "rdump /results $results/guest" guest.img >"$results/debugfs.txt" 2>&1 || :
tr -d '\r' <"$results/guest-console.log" >"$results/guest-console-normalized.log"
console="$results/guest-console-normalized.log"
# A guest Oops/panic invalidates all subsequent measurements even if the
# userspace oracle happens to print a pass. Preserve the full console.
oops_pattern='(^|[[:space:]])(Oops:|BUG: unable to handle|kernel BUG at|Kernel panic|#PF: supervisor read access in user mode|note: .*exited with irqs disabled|general protection fault)'
set +e
grep -Ei "$oops_pattern" "$console" >"$results/kernel-oops.txt"
oops_rc=$?
set -e
if [[ "$oops_rc" != 1 ]]; then
    echo 'FAIL: guest kernel Oops/panic or log gate error; HID results invalid' >"$results/status.txt"
    exit 1
fi
if ! grep -Fx NATIVE_GAMEPAD_HIDRAW_EVDEV_PASS "$console"; then
    echo 'FAIL: independent actual guest UHID runtime gate did not complete; Wine HID not established' >"$results/status.txt"
    exit 1
fi
if [[ "$rc" != 0 ]] || ! grep -Fx GUEST_EXIT=0 "$console" || ! grep -Fx UHID_GAMEPAD_GATE_PASS "$console"; then
    echo 'FAIL: native guest UHID passed; guest Wine HID gate incomplete/failed' >"$results/status.txt"
    exit 1
fi
grep -Fx UHID_GAMEPAD_GATE_PASS "$results/guest/results/gate.txt"
grep -Fx NATIVE_GAMEPAD_HIDRAW_EVDEV_PASS "$results/guest/results/native.log"
grep -Fx UHID_DESTROY_PASS "$results/guest/results/native-fixture.log"
grep -Fx FIXTURE_SERIAL_GONE "$results/guest/results/native-fixture.log"
[[ "$(grep -c '^NATIVE_HIDRAW_STATE_PASS ' "$results/guest/results/native.log")" == 3 ]]
[[ "$(grep -c '^NATIVE_EVDEV_STATE_PASS ' "$results/guest/results/native.log")" == 3 ]]
[[ "$(grep -c ': OK$' "$results/guest/results/wine-bytes.txt")" == 9 ]]
grep -Fx WINE_READONLY_NONROOT_ACCESS_PASS "$results/guest/results/wine-bytes.txt"
grep -Fx WINE_READONLY_NONROOT_ACCESS_PASS "$console"
grep -Fx QEMU64_CPU_CAPABILITIES_PASS "$console"
grep -Fx QEMU64_CPU_CAPABILITIES_PASS "$results/guest/results/cpu-capabilities.txt"
grep -Fx GUEST_KERNEL_UNTAINTED_PASS "$console"
grep -Fx GUEST_MACHINE_ID_VALID "$console"
python3 - "$results/guest/results/matrix.json" <<'PY'
import json,sys
from pathlib import Path
rows=json.loads(Path(sys.argv[1]).read_text())
assert [(row['case'],row['state']) for row in rows] == [
    ('pe32-gamepad','PASS')]
for row in rows:
    assert row['prefix_cleanup']=='REMOVED_AFTER_QUIESCENCE'
    assert row['backend_selection']==r'HKLM\System\CurrentControlSet\Services\WineBus\Devices\F123/C402 Hidraw=DWORD:1'
    assert row['generation_before_fixture']=='STOPPED_AFTER_EXACT_REGISTRY_QUERY'
    assert row['capture']=='SEPARATE_STDOUT_STDERR_EOF_AFTER_QUIESCENCE' 
    assert row['phase']=='completed' and not row.get('cleanup_errors')
    for key in ('disk_before','disk_after_boot','disk_before_cleanup','disk_after_cleanup'):
        assert set(row[key])=={'available_bytes','available_inodes'}
        assert all(v>0 for v in row[key].values())
PY
echo 'PASS: real native guest UHID and exact sealed Wine PE32 scoped DirectInput retest; PE64 not rerun' >"$results/status.txt"
