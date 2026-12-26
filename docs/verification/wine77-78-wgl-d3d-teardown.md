# Shared-resource DestroyWindow localization probe

Actual isolated trace 52003836359 artifact17934805597 SHA-256
`56bb40a059fd21af373d390a10b7aa86241aa9c2c3ee5e83bf2622f83fd9e551`
had three timeouts (base77 both ABIs and head78 PE64). Head78 PE32 completed
the exact same suite in 5 seconds with 2 ordinary failures/3 flaky and
next shared-fences assertions. The previous no-debug replay had the opposite
PE32 result. This falsifies deterministic attribution to #78 alone.

All four traces pass d3dkmt.c4202,4204,4206 after the D3D releases 5864–5872.
The next statement from exact stock oracle blob
df9540885f1296e827e9d1c2850b41d5233352a0 (source pin
9375e13e1e0d25bed4aa7b3eaf318def8bcc74bd) is DestroyWindow at 5876,
after destroy_opengl_device. All three timeout console traces last show
a worker running x11drv_context_destroy on a different GL context. The
successful lane logs the same worker operation, then main thread releases
target HWND 0x40064 format9 refs2→1→0, x11drv_surface_destroy, and new
window's wglChoosePixelFormat. In win32u/window.c, destroy_window releases
current/unused drawables after detach_client_surfaces; x11drv context destroy
calls glXDestroyContext. This is evidence for a teardown interaction,
not proof of which lock or thread is stalled.

The standalone PE probe compiles only its small C file (MinGW 32/64), not
Wine. On both exact sealed product archives and original B2 Xorg/fvwm/Pulse
host, it attempts eight iterations of each mode: GL-only, two D3D9Ex
devices without WGL, WGL plus two D3D9Ex, and WGL plus the D3D9/10/11 setup
and release order of the original test. D3D10/11 select the same adapter
by D3D9 LUID. Vulkan/D3D12 and shared resource creation are not exercised
here. A negative result therefore does not exclude an interaction requiring
those missing operations. Every public API phase is logged before/after
with flush. No debug channels are enabled beyond original B2 environment.
The process is bounded at 90 seconds, logs at original 32 MiB, and a
bounded stop (timeout OR cap) retains the last/next marker, not a guessed
cause. No new mode is started in that prefix after a bounded stop.

Sealed runtime, PE ABI, original oracle/boot and embedded inventory,
same-host identity, quiescence and display cleanup are checked. The full
suite is not executed: its final command is replaced solely within this
diagnostic by the standalone PE probe. No original comparator or baseline
is changed. Result is always diagnostic red exit2, and only verified
bounded-stop or completed per-mode statuses are reported.
