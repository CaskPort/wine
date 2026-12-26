# D3D9-only second window boundary

Run 52006271976 job 160797879969 compiled both standalone PE probes and
completed all four lanes with the intended diagnostic exit 2.
Actual artifact 17934943464 outer SHA-256
`f8ae13bc3941dacd75ccf9f797a560d12f270c8caf2dd7c1163c5183ebfb08ae`.
In each runtime/ABI, GL-only completes eight cycles; D3D9-only completes
cycle zero, both device releases and DestroyWindow, and stops at
second-cycle create_window_begin. Logs 799 bytes (PE32) or 557 bytes (PE64)
exclude the 32MiB cap. Per-ABI logs are byte-identical across #77/#78.
Mixed modes are unattempted after that bounded stop by design.

The prior marker covered CreateWindowW and an unbounded PeekMessageA /
DispatchMessageA loop. It cannot distinguish a blocked CreateWindowW,
blocked message retrieval, blocked dispatch, or a continuing message queue.
The original D3D9 test source lines3385–3424 creates a device with
D3DSWAPEFFECT_DISCARD, windowed, hardware vertex processing. Lines5864–5876
release devices and destroy the original window. Wine's D3D9 Release
implementation (dlls/d3d9/device.c 716–763) releases implicit swapchains,
calls release_focus_window, and releases the underlying wined3d device
before freeing the COM wrapper. Crucially, d3d9/device.c4820–4831 only
acquires the focus window for non-windowed devices, whereas this probe
is windowed. Therefore stale fullscreen focus-window hooks are not a
supported explanation here; the swapchain/device teardown remains a
candidate interaction, not proof of lock ownership.

The current probe distinguishes these specific operations without
calling WGL, D3D10/11, or Vulkan directly. Run three modes in independent
disposable prefixes on the exact same host and archives: visible window
only; one D3D9Ex device; two D3D9Ex devices (same actual D3D9-only
sequence that reproduced). Each runs up to four cycles, 90 seconds,
32MiB logs. Source markers bracket CreateWindowW, every PeekMessageA and
DispatchMessageA, device creation/release, and DestroyWindow. Actual
message IDs retain iteration and order. A 257th queued message reports
explicit backlog rather than silently treating a non-drained queue as
success. Markers are separately flushed; partial results report the last
and possible next operation. No new mode uses a prefix without the
original quiescence and display cleanup proof.

This compiles only the tiny PE test. Both embedded oracle and boot pins,
same-host checks, runtime install identity, and raw diagnostic red exit2
are retained. No official B2 claim, no Wine product fix or full build,
no repeat of unrelated suites. If both one and two devices complete,
the prior reproducible hang remains unresolved, not a passing regression.
