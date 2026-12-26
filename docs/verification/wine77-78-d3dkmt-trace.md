# D3DKMT shared-resource teardown localization

The earlier six-suite focused no-debug run 51999096447 remains red.
Artifact 17933700817 SHA-256
`948b760b6b317b624f37e2c9b6888636878cee433c895e7bbcf3d67df5c6740f`.
Base77 PE32 completes the suite in ~5.7 seconds with two failures.
Head78 PE32 and both PE64 runtimes time out at 120 seconds; both isolated
head trace replays reproduce that timeout. All five timeouts last report
`d3dkmt.c:5196` from the D3D11 texture3D resource case. Both head trace
logs end with three D3DKMT device and adapter destroys; no evidence of
entering the next shared-fences test. This does not identify the blocked
call or establish a product regression.

Pristine shared test source 9375e13e1e0d25bed4aa7b3eaf318def8bcc74bd,
`dlls/win32u/tests/d3dkmt.c` blob
`df9540885f1296e827e9d1c2850b41d5233352a0`: after resource case line5196
the remaining quiet cases and shared-resource cleanup lines5864–5876
release D3D12/11/10 devices, DXGI factory, D3D9 devices, Vulkan devices,
OpenGL context, and the window. Helper lines4201–4206 check return from
wglMakeCurrent(NULL), wglDeleteContext and ReleaseDC; line6479 checks
the next shared-fences window creation, and line6486 checks its Vulkan
device creation. Source for the winetest wrapper
`programs/winetest/main.c` lines1584–1586: -e preserves supplied success
reporting. `include/wine/test.h` lines353–360 emit each successful
assertion when WINETEST_REPORT_SUCCESS is enabled.
The #78 versus #77 patch delta is only Wayland touch/pointer identity
and its supporting files; both actual lanes use Xorg. Therefore no
specific product code correction is justified from this evidence alone.

This independent workflow does not rerun six suites or build Wine.
It seals the previously authenticated stock oracle and both product
archives, runs only win32u:d3dkmt once per ABI/runtime on the same Xorg
dummy/fvwm/Pulse host, with the original 120-second suite limit and
32 MiB log cap. It adds success reporting and bounded D3DKMT, COM,
and WGL tracing only for the winetest child; setup is unchanged.
The collected source assertions, including failed/todo assertions,
are in actual order. Repeated helper sites are retained rather than
misattributed; the historical source anchor must be reached.
Direct winetest exit and original raw/XML remain authoritative,
and the previous strict incomplete gate, startup, archive/embedded
module identity, same host, prefix quiescence and cleanup are enforced.
Trace timing is not comparable to the preceding no-debug runs; even
four normal traces do not constitute a product fix or official green.
The diagnostic deliberately exits 2 after evidence capture; the
official comparator and full B2 are unchanged.
