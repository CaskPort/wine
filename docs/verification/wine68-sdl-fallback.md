# C2 scenario 2 — SDL failure direct evdev parity
Issue #23 closed by in-place #37 restoration. The accepted behavior is upstream parity, not a new generic lnxev fallback. When actual SDL initializes successfully, the normal direct evdev scan is disabled. If SDL fails, direct scan remains enabled; an ordinary non-Steam evdev controller is still delegated by the Valve input route, while the synthetic Steam-virtual pad reaches the special branch. This diagnostic does not prove a generic evdev device appears in Windows, and does not change product source.
The initial run attempted exact official archived #68 source merge 4656c10125e51322945ac11eee74bf42f91806e8, run 51321214284, candidate artifact 17658396706, previously used by the genuine UHID guest replay. That inherited seal failed before any runtime. Source #37 startup conditional and valve-device-input patch blob pinned. #49 supplied the proven native synthetic device fixture; PROTON_NO_STEAMINPUT=0 held constant, so this does not retest #25 filter toggling or hotplug.
Actual conditions in independent fresh WoW64 prefixes and PE32/PE64 test binaries: genuine system SDL + exact successful SDL main loop with no error; deliberately incomplete private DSO with the actual SDL SONAME, no constructor/destructor or executable side effects, missing SDL_GetError, STATUS_UNSUCCESSFUL, then UDEV direct input scan and two fixture-specific verdicts. DSO and installed Wine/host lib hashes retained and checked. Normal/failed loader controls run under the same isolated synthetic setup before Wine. No host input nodes or device identifiers collected via the fixture; precheck fails on unexpected direct event/hidraw nodes. No production host library modification. Output evidence separately bounded; prefixes never uploaded.
Local actual C startup branch compiled with all four combinations and old broken mutation rejected. Evidence oracle four positive and 34 negative controls passed. Private failing DSO actually loaded, missing symbol proven, host library hash unchanged. Actual system SDL local control failed with "Could not initialize UDEV" (fresh cloud without umockdev), so the hosted normal lane is explicitly unverified, not asserted successful. Workflow syntax checked. CI remains required. This tests SDL runtime failure, not compiled-without SDL, Wayland-disabled build variant, physical hardware, real Steam, or post-startup hotplug. Actual native input semantics, #25 hotplug, and physical DualSense are separate gates.

## Seal-only retry after run 51957782893

The inherited PR-run archive seal returned exit 1 in the hosted job before any Wine/SDL lane began. The exact evidence ZIP 17914979000 (SHA-256 b73747b0b2d860e3ea63e2fbc702f537582ec452a2351269fa0ae8181021250d) has only source-control PASS, oracle-control PASS and status NOT_RUN. The silent guard did not identify the failed predicate, so no specific PR metadata or archive corruption cause is claimed.

The retry uses push producer 51630307158, source 1e32350341d72d95cfe0eae9c074a612bc86b9b9, tree eecc4c276b61a0f46da51d1b03cb61a77989f6c6, patch tree a80f39b5a7ad488baf69ef44944bb4a66811fb94, series SHA-256 4148e9ff6d6b4b89e72075e04cc543df3dd38ebd289f42699cf685e3ba8d4ff3. Exact candidate 17789856294 (521901877 bytes, outer ca6281c6246f7a107c3ff09692b779fea3f342d91e3f03649715a1374e543b07, inner 3edb9db165971f7ce73c1e3081e9d9ff5919b25fe40cc24a5784a9e828b8ffe7). Its build job was successful and actual native PE32 and PE64 startup controls succeeded; unrelated mouse matrix remained red. The archive and raw startup witnesses were already sealed by the earlier Weston diagnostic. This retry preserves the producer/job/step/artifact identity, exact candidate manifest and outer/inner hashes, and validates raw startup witnesses with the unchanged oracle blob 6288185901113e2ccd4bb8f728b742980111bd4f. It adds exact producer commit/tree/parent verification and visible phase evidence without recording credentials.

Scope equivalence: both exact source archives were retrieved and applied separately. Old official merge 4656c101... archive SHA-256 d5f75046e9e074425b9da028228c2c80628fd7f440fc90a40be9069b9a9e86ea applied 106/653; new 1e323503... archive SHA-256 8a388f70a4ee10f8157296ba4ad5a0f803df376a0db6637f7097a71a57b20bea applied 106/658. The complete applied dlls/winebus.sys directory is byte-identical, including main, bus_sdl, bus_udev, Unix interfaces and Makefile. Relevant pristine Git blobs and series also match. This establishes the source semantics relevant to this SDL fallback experiment, not whole-install binary equivalence. The product source, SDL fixture, run script, oracle, source contract and both ABI expectations are unchanged.

Seal-only controls: exact synthetic producer/commit/artifact guards three positives and sixteen negatives; actual prior build and PE32/64 startup ZIP bytes independently hashed and replayed through the raw oracle with PUMP_ALIVE/status 00000001 both ABIs. Earlier full candidate bytes independently verified. YAML and shell syntax checked. No new Wine build or product change; fresh hosted four-lane SDL runtime still required.

## Explicit prefix preparation retry after run 51958998853

The push-producer seal completed, including exact archive and installed binary hashes. Verified actual evidence ZIP 17916127842 (SHA-256 648b5a2adee12e5388bf8f4c2c3de915eede06f6186937698b0dca1577c8d02f, 10351 bytes). All four native SDL loader controls succeeded: the genuine SDL actually initialized in the synthetic fixture, and the private incomplete DSO actually loaded with SDL_GetError absent. Synthetic device precheck and host SDL/Wine binary hash controls passed. But all PE32/PE64 normal/failed Wine probes returned 53 during shared fresh prefix bootstrap, with wow64.dll and kernel32.dll status c0000135, before any HID traces. The four servers quiesced and private prefixes were removed. This is a shared setup failure, not a demonstrated SDL fallback product failure.

The next gate explicitly prepares fresh prefixes before the SDL test. It first discriminates using a disposable single umockdev testbed lifetime for wineboot.exe -u, exact required prefix DLL existence, real PE32 and PE64 startup marker and quiescence. If and only if that safely quiesced attempt fails, a separate headless hosted runner boot with WINEDEBUG=-all (outside the mock, following the earlier proven archive boot pattern) may establish the common preparation method. This fallback is setup only and collects no HID trace/device identifiers; no user PC is involved. All four independent actual prefixes must use the same selected method, with no failing DSO or changed registry configuration during preparation. The worker verifies both real PE startup markers and stops/waits for all Wine processes before entering a fresh synthetic testbed. The actual normal/failed conditions still use the original fixture and oracle, requiring new SDL and UDEV loop-start/branch traces as before; setup PASS is not a product PASS.

The Wine process no longer has a file-size limit on its entire filesystem writing. A pipe drains and bounds the evidence output, with a separate overflow status; unrelated prefix writes are not limited by the logger. The old implicit bootstrap and exit53 evidence remains preserved; the exact root cause (mock bootstrap, size restriction, or other setup issue) is not yet isolated. Existing archive seal, source contract, fixture, SDL loader control, PE test executable and runtime oracle are unchanged. Hosted runtime is still required.

Local harness-only controls: eight prep worker fake-process paths (four normal and four negative) verified required DLL guard, both ABI markers, direct-exit-triggered quiescence, retained-pipe drain after release, passive delayed registry persistence, command ordering, and retention on cleanup failure. After successful direct wineboot, wait passively up to 40 seconds for system.reg, user.reg and userdef.reg with valid Wine registry headers before quiescing, and recheck after quiescence. Never inject registry data. Each prep command is separately quiesced in the same selected testbed; the two startup probes use the same prepared prefix. The actual SDL test follows a fresh synthetic testbed/new server and unchanged oracle. Final ten bounded-capture controls verified zero/exact/overflow, exact nonzero exit, direct and external timeout, real detached inherited pipe with bounded return, real detached descendant released after direct-exit marker and drained to EOF, and a 17 MiB unrelated write unaffected by a 64 KiB evidence cap. The capture helper publishes atomic direct-exit and final status sidecars, separately recording direct exit, overflow, timeout, retained pipe and completion. It never signals unrelated processes; an external timeout wrapper is preserved, and only the owned direct process is terminated by the additional hard deadline. The shell starts private prefix quiescence when the direct exit marker arrives, while capture is still draining, so inherited Wine output cannot block cleanup. An unresolved pipe at the post-exit deadline is incomplete, never treated as success. Workflow YAML/bash syntax passes. These are not actual Wine startup results.

The explicit-bootstrap retry (run 51961244165) sealed the same producer
and completed direct wineboot exit 0 with complete bounded capture.
Evidence ZIP 17917033578 (SHA-256
`abe15ecbe094b17b91cbeb359810876602648b55dcee581aad7d0c902e935177`)
contains `REGISTRY_READY_BEFORE_QUIESCE` but no subsequent cleanup
marker; the unknown-server state blocked both the next setup lane and
all actual PE32/PE64 product lanes. The old log did not record which
cleanup command returned what, so the exact cause remains unverified.

The exact applied Wine server source explains a possible no-owner
case: `server/main.c` exits with `!kill_lock_owner` for `-k`;
`server/request.c` returns zero for an absent/unlocked server, and
also on some failure paths. In addition, `-w` exits zero regardless
of the returned `wait_for_lock` status. Neither result alone establishes
quiescence. The shared diagnostic helper now identifies the exact
prefix by its canonical directory, derives the source-defined Linux
server lock path from that prefix's device/inode and UID, queries
`F_GETLK` without creating/truncating the lock itself, and checks
same-prefix staged process identities. A held lock must belong to
a witnessed staged wineserver; foreign/unknown ownership is not
signalled. Bounded exact-prefix `-k` and `-w` commands record exit
codes and bounded output. A `-k` return of 1 is accepted only with
an independently quiescent post-state (not as proof of an absent
pre-state). Both post-observations must establish an unchanged prefix
identity, no held lock, no live same-prefix staged Wine process and
no uncertain process identity. Other kill failures, nonzero wait,
timeout, or unsafe observations retain the unknown-state marker and
prevent deletion or continuation. No generic process kill or alternate
prefix is used. Actual SDL oracle and archive seal are unchanged.

Local controls cover actual Linux lock ownership/release, real
same-prefix process discrimination, decision negatives (unknown/foreign
owner, held lock, retained client, changed identity, ineffective wait,
kill errors and timeouts) and ten mock worker paths. The new mock
`-k` return-1 case succeeds only after independent absence evidence;
the return-2 and wait-error cases remain stopped. These are harness
controls, not actual SDL or Wine runtime success.

## Actual hosted replay — verified SDL route

The exact diagnostic commit `9d7f9f4199551c1c9c210964048c2a95090c3b24`
passed the [hosted run 51962907224](https://github.com/CaskPort/wine/actions/runs/51962907224),
job 160660021986. The evidence ZIP 17918121181 was downloaded and rehashed
(SHA-256 `ac722bcb6fa1e5cf76167e02dadf756e3c745dbae19abef4fa19642add60e904`,
38,833 bytes). The original candidate artifact 17789856294, installer hashes,
startup witnesses, oracle, and fixture remained unchanged. All four lanes used
independent synthetic prefixes and exited zero, with complete bounded captures.

| PE ABI | SDL mode | Direct evdev | Steam virtual branch | Ordinary controller deferred | Result |
|---|---|---|---|---|---|
| 32 | system SDL succeeds | no | not reached | not reached | PASS |
| 32 | forced missing SDL_GetError / STATUS_UNSUCCESSFUL | yes | reached | yes | PASS |
| 64 | system SDL succeeds | no | not reached | not reached | PASS |
| 64 | forced missing SDL_GetError / STATUS_UNSUCCESSFUL | yes | reached | yes | PASS |

The raw Wine logs contain the actual SDL main-loop start/success in both normal
lanes and the actual evdev Steam-virtual-controller and ordinary-controller
routing witnesses in both failure lanes. The native loader controls match the
intended real SDL and private incomplete DSO respectively. The system SDL and
installed Wine binaries were unchanged. Every runtime cleanup independently
proved the same private lock free and no retained process before prefix deletion;
`-k` returned 1 and `-w` returned 0 with two post-state observations. This confirms
why the new cleanup gate can continue without treating a bare return code as proof.

This is a successful archive-only runtime check of the restored routing described
above, not a new product build, actual physical controller test, Steam client
session, or hotplug regression test. The original failed setup receipts remain
historical failures; no earlier result has been reclassified as a pass.
