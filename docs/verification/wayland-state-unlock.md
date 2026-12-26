# Wayland window-state unlock callback

The Wine driver callback `pGetWindowStateUpdates` has two phases:
the first takes non-null output pointers; the second intentionally passes all
four output pointers as NULL to release any host state lock. The native X11
driver implements this unlock phase. The Wayland driver does not hold such a
lock, so its unlock phase must return FALSE without querying or mutating
window state.

Hosted diagnostic run [51626658809](https://github.com/CaskPort/wine/actions/runs/51626658809)
reproduced a PE32 `GetMessageW` failure with status `c0000005`.
The same-thread trace recorded a write to address zero at
`winewayland.so+0x30368`; the exact archived ELF with debug information maps
that address to `WAYLAND_GetWindowStateUpdates`, `window.c:1598`.
The faulting instruction writes through the NULL output pointer in register
r13. The callback is reached from `handle_internal_message` while processing
a window-state update. Independent known-fault and timer controls passed.
This is a pump/startup failure, not evidence of any particular mouse behavior.

The original GE donor (04d3c4c5967965c37a7447e65fcdcdfad1425d1b) already handles
the unlock phase. The donor is moved byte-for-byte from the disabled early
ge-em-fixups position to `ge-wineland-child-rendering/0093`, after the
callback-introducing and child-rendering patches. The old placement still
fails strict cumulative replay; the late placement passes all 106 patchsets
and 658 patch files.

The native contract test `scripts/ci/test-wayland-state-unlock.py SOURCE_ROOT`
compiles the exact applied callback with mocked host/window dependencies.
The all-NULL call crashed with SIGSEGV in the old source and returns FALSE
without any queries, locks or changes in the repaired source. The ordinary
missing-window, pending-state consumption, focused restoration and placement
cases pass both before and after the change.

This proves the source contract and patch application only. A newly built
Wine candidate must also pass the original Wayland observer startup test
before running the independent real virtual-seat mouse matrix. No Picasa,
physical-input, KWin, or mouse-regression fix is claimed here.

## Clean Wine 12.0-rc1 integration candidate

The pending #59 sync head is `6412bf8f4074ee229683e0c9d69ae3b42361cbda`
(`sync/20261212-9375e13e1e0`); develop remains at `6d6f6787686aecefc574c47967e1da9051d456a7`.
This draft isolates the unlock prerequisite on the pending sync lane rather
than copying the diagnostic or MPEG media commits. Final promotion must
follow the repository's develop/CI policy once the sync base is integrated.

Exact clean #59 archive SHA-256
`5d1d76f0c1c80a22a54f9d7caef8d1059729a36ebe44795fd886ce7bc04e9b2f`.
Clean baseline: 106/649 applied. The exact old callback native test returns
SIGSEGV for the all-NULL request and passes four ordinary controls. The
late placement is byte-identical to the disabled donor (SHA-256
`8f2602739ef6557bc41a59e1e7395bc9bf7a639722167a3d642ae9cb3f1e09c9`).
The isolated candidate passes lint-series, strict cumulative dry-run and real
apply (106 patchsets / 650 patches) and the five native callback controls.
Applied `dlls/winewayland.drv/window.c` SHA-256
`22e2125dbe258474ad584b34d349597373fe5b9ddcc90c25b83f379368ae0b12`
and `dlls/win32u/message.c`
`af040eca82c470eeb929e5532b06fbb0a4777c5b7013957f0e835907ed4a55b8`
exactly match the earlier verified Wayland producer.

Prior actual Wayland startup PE32/PE64 passed in producer
[51630307158](https://github.com/CaskPort/wine/actions/runs/51630307158)
(head `1e32350341d72d95cfe0eae9c074a612bc86b9b9`, candidate artifact
17789856294, outer SHA-256
`ca6281c6246f7a107c3ff09692b779fea3f342d91e3f03649715a1374e543b07`,
inner `3edb9db165971f7ce73c1e3081e9d9ff5919b25fe40cc24a5784a9e828b8ffe7`).
The producer's separate mouse/OLE matrix remained red; do not infer a mouse
fix from startup success. The product-only clean base itself has not been
rebuilt or run. This is a distinct prerequisite for the subsequent touch
identity draft, not the already merged #46 motion/activation correction,
and not a release approval.
