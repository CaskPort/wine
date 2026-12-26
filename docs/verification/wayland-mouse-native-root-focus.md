# Wine #26: native Wayland mouse frame, move/resize and root focus

Product-only draft on exact #77 unlock prerequisite
e68c2e92e578c27aaa168d58a0693e8e2fa18b2b (pending #59 sync
6412bf8f4074ee229683e0c9d69ae3b42361cbda). This is a sibling of #78
touch identity, not another unlock or touch change. No #68 media or RTSP
patch, new diagnostic workflow, generated source, master/release or direct
upstream file modification. Final promotion follows the repository's
develop/CI policy after prerequisite review.

## Scope

- 0094 separates unlocked relative raw and absolute legacy pointer motion
  (one physical motion must not move the Windows cursor twice), preserving
  locked relative legacy motion and flushing raw-before-wheel.
- 0095 reconciles the initiating left-button logical state only on native
  focus loss following a matching xdg-shell interactive move/resize serial
  and HWND. The request alone is not acknowledgement. Other buttons,
  different windows, new press generations and ordinary capture/OLE leave
  do not trigger the delegated cancellation.
- 0096 flushes the pending pointer frame before matching native leave,
  preserving a real final relative raw sample, not fabricating a global
  coordinate or a Windows leave event.
- 0097 adds authenticated native simple-root focus generation tracking to
  the server, with exact owner/desktop/full-HWND/role generation checks.
  Unsupported roots with native subsurfaces fall back to ordinary coordinate
  tracking; unsupported status is sticky until the full HWND lifetime ends.
  Capture continues existing coordinate behavior. Native child, popup,
  cross-process and reparent semantics are bounded by native/source controls;
  not a claim of equivalent arbitrary native subsurface runtime, exact
  capture behavior, physical hardware or Windows global pointer query.

All four patches and four extracted native test scripts are byte-identical
to the actual combined diagnostic head
a9ca593c2ab1b06c08e94f7469372948b9f39dce. The 0093 prerequisite is already
in #77 and is not duplicated. Series remains unchanged.

## Clean source proof

Using all pristine affected source files and complete server/include inputs
from the exact #59 archive, the clean #77 + four-patch mouse stack passes
lint, strict cumulative check and real application (106/654). Nine applied
input, message, window, native-pointer, header and server post-images match
the actual diagnostic source hashes byte-for-byte. All generated protocol
outputs also match that diagnostic: protocol version 999,
set/get_window_host_pointer_focus handlers present, get reply 24 bytes,
SHA-256 header 813e1afabfef34306e386a6c39b5d13db5781471fa0ac4d6628eb5bca5ca2ef2,
handlers 48002705ee81c24b10538c4fe5e993dfdc56119d653c677c1cc3a42b469cde4d,
trace 32aac1506a4a8acc2f6a1aad8c2985ba6c6a448b0eadc17f8bdf249c6f2b7306.

Exact native controls on the clean mouse source: unlock 5, frame split 11,
delegated handoff 23, leave-frame 11 and simple-root focus 45. Historical
red controls for 0094 (9), 0095 (7), 0096 (8) matched their expected old
failures; 0097 prepatch fixture rejects absent contract. Reapplied all
four patches, confirmed exact post-images again. The controls compile
actual extracted callbacks under mocked boundaries; they are not a Wine
build or runtime result.

Sibling union with #78 (touch after ge-wineland-child-rendering per its
series insertion) separately passes strict cumulative 107/655 check and
real application without changing either patch. Comparing the union
against the clean mouse-only applied files changes exactly the five
touch-owned source paths: server/protocol.def, server/user.h, server/window.c,
server/queue.c and dlls/winewayland.drv/wayland_touch.c. This is source
coexistence, not a reason to claim the unbuilt combined mouse+touch runtime.
Do not mix separately built client/server protocol artifacts.

## Actual combined diagnostic runtime (not this clean product package)

Run [51968393605](https://github.com/CaskPort/wine/actions/runs/51968393605)
at exact head a9ca593c2ab1b06c08e94f7469372948b9f39dce succeeded for the
build and both real Sway PE32/PE64 virtual-seat jobs. Exact same archive
artifact 17922708365, outer SHA-256
b641d4797eaa683bb3f6767e15cf06d0ba55a87d96567edee457597afd3edb38,
inner d13d0f726821a611dd605c2fa877d0c920ab43dc85092fc1dff7d55d405c0343.
Runtime evidence PE32 17922402990 SHA-256
47389496b7721119ffda8e7bc874481923628e7cb0c0b857cb1fb82a8e947999,
PE64 17923276100 SHA-256
21bc57347c4b240f287d1fcab0cb94ab6bfd36b9c08e3445d2c40b4dd8ed1298.
The original 23-case mouse/OLE matrix passed on both ABIs (46/46);
each also demonstrated 10 independent tracking PASS cases and one
capture OBSERVED, not an additional pass. Real final leave raw sample
without fabricated legacy movement plus three compositor handoff
witnesses passed per ABI. Previous 19/23 diagnostic and earlier failure
logs remain historical, not rewritten. Actual touch #78 is independent.

The clean product-only package has not yet been built or run. Standard
PR patch/build/boot CI and a subsequent independently sealed archive-only
real virtual-seat replay are separate requirements before promotion, no
merge/release claim. Picasa, KWin, physical devices, actual games, native
independent subsurfaces/cross-process runtime and assembled Proton were
not established by the bounded synthetic Sway matrix.
