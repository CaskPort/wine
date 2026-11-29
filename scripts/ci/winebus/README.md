# CaskPort Wine #32: UHID runner feasibility

This is a prerequisite probe, not a Wine or DualSense test. Run the real mode
only on a disposable Linux VM/runner intended to create a temporary virtual
HID device. Use the same unprivileged account, kernel, container, and device
policy planned for the later test. A local sandbox result is not a hosted
GitHub Actions result. Do not use a developer's or user's desktop and do not
load host modules, change permissions, or create device nodes to get a pass.

```sh
cc -std=c11 -O2 -Wall -Wextra -Werror -pedantic -o uhid-probe uhid-probe.c
cc -std=c11 -O2 -Wall -Wextra -Werror -pedantic -o test-uhid-probe test-uhid-probe.c
./test-uhid-probe   # synthetic transport only; no real HID device
timeout --kill-after=2s 8s ./uhid-probe --isolated-runner
```

The real probe opens only /dev/uhid with no symlink following, checks it is a
character device, creates one vendor-defined virtual device, waits for the
kernel START acknowledgement, requests explicit destruction, waits for STOP,
and closes the handle; closing also destroys a surviving device on error.
It never opens an existing input/hidraw device, collects device names/serials,
or sends a HID input report. The outer timeout covers kernel operations that
might block even with nonblocking event reads.

| Exit | Status | Meaning / lane behavior |
| --- | --- | --- |
| 0 | PASS | Real START and STOP observed. Eligible to attempt hidraw integration; not automatically verified. |
| 77 | UNSUPPORTED | Absent, denied or unsupported at open/create. Run the separate enumeration lane; route real hidraw to isolated hardware/manual. Do not call that scenario passed. |
| 78 | SKIP | Isolated execution not requested. No kernel-device attempt. |
| 1 | FAIL | Invalid invocation, unexpected I/O, protocol/handshake or cleanup failure. Investigate; do not treat as unsupported. |
| 124 or 137 | FAIL | Outer watchdog timeout (harness should generate explicit failing status). |
| Other nonzero | FAIL | Tooling/run failure, not a capability absence. |

CI should retain the exact status, stage, errno, runner image and kernel in
the summary/artifact. Missing compiler, missing probe binary, segfault and
timeout must not become skips. Whether an UNSUPPORTED lane blocks publication
is separate policy; a successful optional job must show the scenario as
UNSUPPORTED/manual, never PASS. A PASS should be followed by a separate proof
that the runner user can open hidraw nodes for only the fixture (not host
devices) before introducing controller protocol fixture cases.

## Enumeration lane (separate from UHID)

* Start with synthetic/redistributable udev/evdev fixtures on a clean Wine
  prefix and deterministic baseline. Never record a user's hardware. Use a
  confirmed mock fixture reaching the same Wine path; an empty enumeration
  without the positive control is an invalid run. Isolate Wine processes and
  assert fixture identities/counts only, not anything seen on the host.
* SDL-init failure (#23): pin the reviewed upstream-parity expectation; the
  SDL-less lane should not invent an evdev-only fallback. Add SDL-present plus
  same fixture and a controlled failing/absent SDL variant as distinct cases.
  No-Wayland remains a separate build variant, not an SDL-failure substitute.
* Two identical DualSense devices (#24): distinct synthetic identity, same
  VID/PID/usage. Assert the first remains present when the second is added,
  independently of the non-hidraw registration filter. If mock ioctl
  coverage is insufficient, keep event/transport validation manual or UHID.
* PROTON_NO_STEAMINPUT (#25): same Steam virtual input fixture with the flag
  off/on, exercising hotplug with a real mock devnode, plus an unaffected
  negative-control controller. Both lanes must see the add event; assert that
  only the flagged virtual input is absent from Wine. Dynamic add/remove
  requires libumockdev Testbed, not CLI-only umockdev-run.
* Later: normal evdev enumeration, matched hidraw/evdev identity, #27
  descriptor-version assertion once policy selects the expected value. A
  static sysfs mock is not proof of real HID ioctl/report behavior.

## Local evidence

Built both binaries with the above warning flags. Synthetic socket-based
transport tests passed (full write, short lifecycle events, timeout,
malformed/unexpected event rejection and errno classification). Default path
returned SKIP/78; isolated-path invocation in the available sandbox returned
UNSUPPORTED/open/ENOENT (77). /dev/uhid and umockdev-run are absent here.
No hosted runner invocation or Wine enumeration was performed.

References: [Linux UHID ABI](https://docs.kernel.org/hid/uhid.html);
[Linux 6.17 UHID implementation](https://github.com/torvalds/linux/blob/v6.17/drivers/hid/uhid.c);
[umockdev scope and Testbed API](https://github.com/martinpitt/umockdev#readme);
[CaskPort issue #32](https://github.com/CaskPort/wine/issues/32).
