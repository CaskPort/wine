# Wayland delegated move/resize and final raw frame diagnostic

The existing Wayland frame-split candidate `b470cb34d7c5744806fa45d908fc591936c27ac9`
was run with real native Sway 1.11 input and verified foreground-only Raw Input.
Run 51955141441 completed 19 of 23 mouse/OLE cases successfully on each PE ABI.
All three coordinate witnesses passed. The four failures were missing
`WM_MOUSELEAVE` and stale left button state after compositor move/resize
(caption, repeated caption, resize). Compositor geometry changed and stopped
on the host release. The latter two begin with the stale state from caption.

- 0095 reconciles logical Windows left-button ownership only on matching
  native focus loss after a valid xdg move/resize request correlated to the
  originating left press serial and HWND. It does not cancel at request time,
  because the compositor may reject a request. The protocol allows device
  focus to be lost and never return. An actual native up before leave cancels
  pending state. The same-HWND matching native up after logical cancellation
  is suppressed only absent a new press. Other buttons, windows and device
  instances are not cancelled. The Wayland seat aggregates physical devices:
  this is logical ownership reconciliation, not a claim of physical release
  or exact Windows timing during a host grab.
- 0096 flushes a pending pointer frame before matching native focus loss.
  It preserves the existing raw/absolute split, including the real exit
  relative delta without inventing a global cursor coordinate. It does not
  implement a new Win32 tracking notification, so a missing
  `WM_MOUSELEAVE` remains an actual failure.

The build-free C fixtures exercise extracted product callbacks with mocked
Wayland and server boundaries. Run their historical red and fixed green
checks in patch order. Hosted verification then builds one WOW64 package,
seals the exact archive, and reuses it for both PE32 and PE64 native Sway
lanes with real virtual seat input, not Win32-injected mouse events.
The original 23-case matrix is retained, plus separate raw-exit witness and
logical handoff-before-host-release/real-release/no-duplicate witnesses.
The full runtime remains red if any original case fails; no lock activation,
real application, overlay recovery, physical hardware, merge or release
claim is made.

Historical evidence:
- https://github.com/CaskPort/wine/actions/runs/51955141441
- https://github.com/CaskPort/wine/actions/runs/51953848398

Source: bundled `dlls/winewayland.drv/xdg-shell.xml` move and resize requests;
`dlls/winex11.drv/mouse.c` X11 move/resize polls physical button state,
which has no equivalent client-side global query in native Wayland.
