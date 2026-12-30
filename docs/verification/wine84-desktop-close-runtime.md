# #84 affected-source named desktop idle close witness

Diagnostic add-only child of parent 796379ad76386c655020f6c5f7d2a68866a84c81
tree 7d27febcfbdddf649f07b23f58a6aec8e51148b2. Normal #84 product
head 7929f9d32999fb91ca1efdf96ad261f3f6d1da67/tree
6fbca10aaeb784642859f21b330d3087265a8733, direct clean #59 base
6412bf8f4074ee229683e0c9d69ae3b42361cbda. Normal build 52003188377/job 160788023734 completed successfully;
the separate patch-check 52003188376 also succeeded. This witness
never rebuilds Wine. GitHub still reports open draft #84 with exact
base/head and synthetic merge fce0a98aeffcc140f8e3ae2ba3f9cfd39e9200c0.
Actual merge object independently retrieved: parents 6412bf8… and
7929f9d…, tree 6fbca10… and patch subtree
8400ec17c25f3fa505f28e3d8b943c3627ae55ef. The exact merge series
bytes have SHA256 92deba7fd6657a096df6594c521347c6613c68c48094e22d9b1704c0a75d3ae6
and match the product payload. Candidate package 17934474924
(521,554,915 bytes, outer SHA256
f810392cfd0f5418eac6ab566fc971187c6c78f8981eeb77e485f51f1ae14caf,
expires 2027-01-02 21:10:36 UTC), same-package boot 17935732473
(858 bytes, SHA256
a06e48233f8168b6fa28b29ffcc5ec86d04bcbba14949897db5b71dddc8790ff,
expires 2027-01-02 21:12:07 UTC). Small boot ZIP independently
verified both actual PE32/PE64 success markers and tested inner SHA256
23b644930958b1f93d4c256c1d22bfef3de7ba74cc92ca5a4c1afaab1c3246ec.
Old #68 metadata and same-package boot independently reverified.

Package outer metadata is authenticated but large package bytes are
not downloaded locally. Hosted workflow verifies actual merge ancestry,
tree, patch subtree, both complete archive seals and manifests. Candidate
inner byte count is not independently available in the boot receipt;
the exact outer seal binds the unique member's size, so hosted extraction
derives it under positive bounded size and exact existing manifest,
streaming-copy and inner digest checks, reporting count and provenance.
A null candidate object would still fail before package download.
Old #68 17658396706 uses identical affected applied server/winstation.c
preimage SHA256 ad1b0cf08ffd368ccf4700d5d79b5652600149171cf843ee596ec763cf8404d4,
not clean #59 full-product baseline; candidate postimage
a23305590b4bd1ade4ead648e7446e852ec78f65a580ba2582e62f287c036e80.

## Real named desktop sequence

Same authenticated archives each extracted privately, same synthetic
home/prefix and Xvfb in a loopback-only runner namespace, no user files.
Use the validated foreground server fixture (only empty drive_c before
server; actual server creates Windows/system32/syswow64; no hives or
dosdevices before boot). Exact server PID/starttime/F_GETLK throughout.
Direct server -f -d1 -p45 is an instrumented launch, not normal boot
equivalence. No extra boot controls or full Wine build.

Three distinct named virtual desktop cases per archive: explicit
2500 ms, explicit 0 ms, then default (old held default does not affect
prior explicit controls). Invoke real explorer.exe /desktop=name,800x600
with a disposable PE64 child command. Actual Explorer source creates
and selects named desktop, creates desktop manager window, then launches
the child and enters its message loop. The named desktop is not
Default, so GetDesktopWindow (not GetShellWindow) identifies its owner.
The child requires exact desktop name, real desktop window class,
different owner PID and actual explorer.exe image, then creates/shows
its own window and verifies window ownership and no other visible
desktop window owner. The child stays alive two seconds, checking both
windows and manager survival. Explicit controls call private Wine
SetUserObjectInformationW(index1000) with exact ms; default never
invokes that setter. Destroy only child's own window; child returns
normally, with a separate flushed bounded report file. The child
does not post WM_CLOSE to the desktop manager or make any system
shutdown/flush request.

Exact server trace request/reply mappings tie Windows first-thread
PID/TID to actual independent staged OS PID. Manager PID must also
equal the direct launcher PID and host explorer.exe comm. Exact
PID/starttime active state of both while the child READY receipt is
present, independent child disappearance plus server self-exit code0
and process-death trace, and independent owner death/rc0 are required.
Explicit setter request successful reply must originate from the child's
first thread and use the exact relative timeout display (+2.5000000,
0), or no setter for default. Host observes every 50 ms; allow
bounded scheduling tolerance ([-0.35,0.7]s immediate, [0.45,3]s default,
[1.75,5]s explicit 2500). The immediate timer may close the manager after the last Wine
thread leaves but before the child Unix PID disappears; only with the
finished child report, actual normal self-exit requests in order, and
both death witnesses is that bounded negative host skew admitted.
Candidate three real manager exits required.
Old expected default is same-manager still alive through 8s after
normal child exit; explicit controls must still exit. If old also
exits in expected default window, preserve baseline-red-not-reproduced
rather than manufacture a red. Desktop windows enumeration is not a
complete proof no invisible thread ever attached; the separate real
named desktops and explicit controls give additional discrimination.
No claim that the global server exited or all service apps exited.

Only exact lifecycle lines and sanitized numeric request/reply/exit
events retained from the existing bounded streaming filter. Complete
raw request trace is not uploaded. Any stream errors, source crash
signature, ambiguous mapping, invalid lifetime evidence or time
bounds fail closed. Freeze per-case selected events and role receipt
before exact-prefix cleanup; cleanup is separate and never counts
as desktop close. No historical SIGSEGV cause claim. Previous
ordinary/foreground held and startup fixture results unchanged.
PE32 named desktop runtime and actual candidate runtime not yet run.

Local synthetic oracle tests exercise true paths and reject wrong
process/window/timeout/exit/case receipts. Exact authenticated old
instrumented fixture raw log provided real first-thread request/reply
and self-exit/death parser controls without downloading large archive.
Strict host GCC syntax against real candidate Wine headers also passed.
Real PE64 compile and actual Wine runtime gated to hosted workflow.


## First actual replay: explicit desktop enumeration fixture correction

Run 52009909041/job 160809606612 failed after exact package admission,
actual PE64 compile, corrected boot directory fixture and independent
cleanup in both roles. Authenticated evidence artifact 17935394845
(14,134 bytes, SHA256
58ee65e9ce6a9b9f79829937610a0843ef01df185b5918579f7bb0ee376ad2a2)
has identical first explicit2500 child report in both roles:
CHILD_FAIL unexpected named desktop window owner 5.
No READY, setter or lifetime samples; zero/default not attempted.
Neither runtime product path is proven; original red retained.
Candidate complete authenticated inner archive byte count was 521,554,082
and exact inner digest matched. That count is now independently
pre-pinned, no hosted derivation needed on subsequent runs.

The prior test conflated EnumDesktopWindows API failure and callback
rejection with one message. Last-error 5 means access denied if from
the API, but the old callback could return FALSE while stale last-error
remained. The raw failure does not distinguish them. In identical
old/candidate applied dlls/user32/win.c
bcf88ee21bd2b61e80dfa3358f738c14f17a5714 and server/window.c
7843f27cda778f048098d3ee180037ad8f7447ea, the public non-null
EnumDesktopWindows call builds a list through get_window_list;
the server explicitly calls get_desktop_obj(..., DESKTOP_READOBJECTS).
GetThreadDesktop simply returns an already-associated handle in
get_thread_desktop, not a newly requested enumeration access right.
The test now explicitly opens the already verified named desktop
using public OpenDesktopW(..., DESKTOP_READOBJECTS), verifies its
name and separate handle, uses it for both enumerations and closes
it before the normal child exit. This requests the correct right,
does not bypass permissions or change a product access check.

The callback records count, invalid owner IDs, and bounded first
foreign PID/window/visibility independently; API failure reports
exact last-error and callback count. Success still rejects all
foreign or invalid owners (including hidden windows), requires the
actual child window counted exactly once and verifies accounting.
The normal READY/DONE report now includes both positive bounded
enumeration counts and the external oracle requires both. No
loosening of source trace, owner identity, actual child and manager
exit or timing requirements. If a real foreign owner appears,
the new evidence distinguishes that from access failure.
Actual extracted callback harness tests correct read handle, denied
handle, visible and hidden foreign windows, missing child and invalid
owner. Existing synthetic oracles plus authentic old failed receipt
retained red; hosted rerun verifies same prior run/artifact and
executes the prior fixture regression before the corrected runtime.
No large package re-download locally or duplicate Wine build.

## Second authentic fixture red: remove the observer's own console

Run 52010824539 (diagnostic head `40a570f475571ff0178bbf1e175d05e423c6829d`)
artifact 17935759891, 16,814-byte outer ZIP SHA256
`ff69e6002c9503da90d61d00334fe8a6f814224eefd27a2c79a9c645a0deb808`
has both exact package admissions and cleanup receipts. Both stop before
READY at explicit2500; the callback actually ran. Each enumerated 11
windows: 6 manager-owned, 3 child-owned, child present once, zero invalid
owners, and foreign PID 400 (hidden in baseline, visible in candidate).
No timer was measured and default/explicit0 did not run.

The exact artifact's `pe.txt` records `PE32+ executable (console) x86-64`;
the earlier compile command used -municode without -mwindows. This is an
observer defect: it creates a console application to test a desktop with
a known GUI child. At the pinned baseline and candidate merge objects,
the pristine blobs for programs/explorer/desktop.c
`ce70c5dd79dd41836deb5014c4fcf3d48b04f55d`,
dlls/kernelbase/process.c
`22ca5bac61d38249586207b8195c2b0b1abe9d64`, and
dlls/kernelbase/console.c
`8f9fa585ffcbc90d76978bcfa5f6469a6e0ca5d8` are identical.
Explorer's manage_desktop creates its command with CreateProcessW flags=0.
Kernelbase constructs process parameters using the parent's console or
CONSOLE_HANDLE_ALLOC when absent. init_console invokes alloc_console only
for IMAGE_SUBSYSTEM_WINDOWS_CUI in that case; alloc_console starts
conhost.exe. These same source statements remain in the separately
applied current integration tree. This is a concrete mechanism by which
the witness can introduce an unexpected console window and extra users.
The authentic server trace maps child PID 380 (normal self-exit request
with code 2 due to the fixture assertion), then foreign PID 400 (self-exit
request code 0 after the child's failing exit request), consistent with
that mechanism. This receipt has no foreign image identity, so it cannot
prove that PID 400 actually was conhost.exe.

Correct the fixture by compiling the file-reporting witness explicitly as
GUI subsystem with -municode -mwindows. Independently validate the
actual linked PE optional header (x86-64 PE32+, executable, GUI subsystem
2, not DLL); reject CUI subsystem 3, wrong machine/magic, malformed
header and overlarge binary. Runtime rejects any attached or allocated
console through both GetConsoleWindow and GetConsoleCP before setting the
timer, on READY and before child exit. Strict named-desktop enumeration,
owner identity, actual window count, source trace, process exits and
time thresholds remain intact. No foreign PID/image/class exception was
introduced. If a foreign owner remains, record only bounded public-API
identity evidence (image basename, TID/PID, liveness, window ownership,
named desktop identity query, ConsoleWindowClass match) before failing;
the missing READY case now fails immediately when the completed child
failure report is present. An image-name guess never changes admission.

The local oracle regression rejects the old real console-fixture result
and preserves its two failure rows; nine local tests cover the stricter
PE admission, enumeration controls, historical evidence, and existing
lifetime assertions. Host GCC with exact Wine headers verifies C syntax;
the actual MinGW GUI link and same-package runtime remain hosted gates.
Both package/boot pins are unchanged. No Wine rebuild, no changed
product patches, no reliance on another user's desktop.
