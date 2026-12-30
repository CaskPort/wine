# Native Wayland touch pointer identity

## Exact observed regression and repair scope

The existing #26/#46 motion and activation fixes are already present in the
Wine 12.0-rc1 sync base; this patch is a separate identity repair. Genuine
Weston runtime [51640967815](https://github.com/CaskPort/wine/actions/runs/51640967815)
showed actual contacts 0 and 1 failed GetPointerType in both PE32 and PE64
(0 rejected; 1 identified as mouse), while slot7, movement and overlap/reuse
otherwise worked. The source passed the Wayland signed 32-bit wire ID directly
into WORD. Equal low words can collide (0 and 65536); blindly adding 2 is
not a general fix.

The server assigns unique active desktop IDs 2..65535 for mapped Wayland
contacts, keyed by full target window generation and full signed wire ID.
The driver passes both words via SEND_HWMSG_TOUCH_ID. Legacy source identity
and low word (including 0/1) are preserved when available; only a simultaneous
mixed-source collision needs another ID. Normal Wayland cancellation retains
the existing UP route; actual cancellation semantics are not certified.
Unknown/stale updates, duplicate down and alien/invalid target windows do not
create new mapped contacts. Device/window teardown retires mappings and
timeouts; pending unpromoted contact does not synthesize a click, while a
previously promoted button uses the existing UP tracking route. Native C
unit controls cover this behavior; no actual device removal, X11 or
cross-process runtime parity is claimed.

## Actual sealed hosted evidence — diagnostic stack, not this clean binary

The exact [51954849502](https://github.com/CaskPort/wine/actions/runs/51954849502)
hosted diagnostic succeeded, head
`60e0e0fe24a2a743f3de38b6aa2f2df7df549e08`,
patch tree `da7cc76db4288c337858c24a0d5008be71a669e4`.
Candidate artifact 17917325511 outer SHA-256
`cf57cbefd5d0b0b1ffcdfafe42206f3e68dc12bc8969928ff4b00978fa60a7d7`,
inner SHA-256
`ca1119d6aea63bc8dd49f9443e032aa2422b6da4e78b4cd766d0dd4c580867fc`.
Runtime ZIP 17916624957 outer
`4bc0b07d927c71600d2a809cd76e7d82403df721f20cbef4b4e88866bcac2050`
and build evidence 17917430173 outer
`634ba0f241b8cecf459bd3be6106b1c2c6ce48cda2bd5b3acf3edf5b17827ca5`.
Both actual PE32 and PE64 exit 0 with all five original unmodified oracle
witnesses: genuine compositor touch wire, driver-only changed path, slot7
movement, simultaneous contact movement/reuse, and valid contact ID API.
Actual sealed Winewayland SHA-256
`728a44442c6979759e1d13748d4b1eb7b8b4363ef607b7653c34cd23084312d4`,
wineserver
`4fe4f97ad32fb815d9ab8622e52a9c98938bbe6f57e7bcbd2b4327b5e86bb4dc`.
These are actual tests of the diagnostic archive only.

## Clean product integration

This draft depends on the separate late-placement 0093 Wayland window-state
unlock prerequisite on pending #59 sync head
`6412bf8f4074ee229683e0c9d69ae3b42361cbda`
(`sync/20261212-9375e13e1e0`). Develop remains the older
`6d6f6787686aecefc574c47967e1da9051d456a7`; final promotion follows repository
CI/develop policy after the pending sync is integrated. The separate 0093
prerequisite fixes the known startup NULL callback; omitting it risks failing
before touch events. This patch does not depend on the unrelated media
draft #68. No diagnostic workflows, media changes or generated files are
included.

The exact #59 baseline applies 106/649. Touch alone applies 107/650
but lacks the runtime unlock prerequisite. 0093 alone applies 106/650.
Combined clean prerequisite + touch strict dry-run and real apply pass
107/651, lint-series passes, and standard tools/make_requests regenerates
SEND_HWMSG_TOUCH_ID 0x08. The exact old driver/GetPointerType source
control shows all three planned failures; the new native C test passes wide
and negative IDs, collisions, lifecycle and capacity, actual driver packing,
server dispatch, full-handle conversion and teardown/mouse promotion.
The prerequisite callback test passes all five native controls on the
combined tree.

The following combined applied files are byte-identical to the successful
diagnostic source: server/{queue.c,user.h,window.c,protocol.def,user.c},
dlls/winewayland.drv/{wayland_touch.c,waylanddrv.h,wayland_surface.c,wayland.c,window.c},
dlls/win32u/{input.c,message.c}. The diagnostic's other media patches and
workflow/fixture files are omitted, so this proves targeted applied source
parity, not whole-install binary parity. The clean branch has not been
rebuilt or real-runtime tested separately. It remains draft/unmerged;
runtime cancellation, multi-process actual touch, X11 parity, hardware
and general mouse behavior remain outside this gate.

Run the source controls on an applied tree:
```bash
python3 scripts/ci/test-pointer-id.py SOURCE_ROOT
python3 scripts/ci/test-wayland-state-unlock.py SOURCE_ROOT
```
For old red replay, apply all patches except ge-wayland-touch-identity to a
disposable checkout, then invoke scripts/ci/test-old-pointer-id.py against
that tree; expected exit 1 with three exact contract failures. An exit 0 is
not the expected old-red result.
