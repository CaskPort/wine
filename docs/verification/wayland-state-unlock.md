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
