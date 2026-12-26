# #83 archive-only actual display-mode registry witness

This is a diagnostic child of the successful #29 durable comparison branch
`c643f99402c0c9e56b62e2c74530e2b35033fee8`, tree
`d92ed1144a5072acbda227a8b7773508402a9ddd` (run 51983109215).
It changes no Wine source, builds no Wine package and is not a product
test promotion. Normal #83 build, package and boot workflow run 51985526785
(job 160731591659) succeeded. The candidate is now pinned to head
`9cccbe9e9f6776ed87741e1c4a698193a600f819` and exact synthetic merge
`4ad838b343d808a7f2ed989ef10f30d5b19d3bfa`, parents
`6412bf8f4074ee229683e0c9d69ae3b42361cbda` and head, merge tree
`fb6b7a762ad662f57d6784f6a133cc59a77c4078`, patch subtree
`95ef93c6e9bc5686ed0391f85295a6f382318735`,
series SHA256 `e715a86b848315f95d083228df4ab73a5290f1bab3c34e29b3c343d64d6480cb`.
Candidate artifact 17929987607 (521,116,732 bytes, outer SHA256
`b8ab30c5213cc03bb9ce4018dcb1600535012ffa6c138c2b254b58f28c8131e7`,
expires Jan 2 19:14:13 UTC) is independently paired with actual normal
boot artifact 17930735437 (865 bytes, SHA256
`a435be058c6764ff00f2183be019c63596795deb0861eefdab7d96387f17fd2c`,
expires Jan 2 19:14:44 UTC), independently downloaded and verified:
both ABI success and tested archive SHA256
`d15cb42ca6f1e007dc2b5d9c39ddcb9481386270344488e3e5082a64e27e8dac`.
Replay run 51996718671 authenticated both complete package archives;
its authenticated evidence artifact 17930998320 outer SHA256
`909c3cb4daecf406f46195df3a369bfd3a77829d847376c0b3168451d6e014df`
records candidate inner count 521,115,899 and exact inner SHA above in
candidate/result.json. That count is now pre-pinned, not guessed.
The new replay still independently verifies the exact outer seal, unique
member set, manifest, inner byte count and SHA, and bounded copying.
A null candidate object or missing inner count fails closed.

Baseline uses old #68 run 51321214284 archive 17658396706 and authentic
same-package normal boot 17657603466; baseline expiry Dec30 11:40 UTC.
Normal boot receipt already independently downloaded, SHA256
`b58c6535f62d7ac6ddcc137ade224b94e031e4ec26261e76626083747e9dca5f`,
tested archive digest and actual PE32/PE64 success markers. Baseline
applied sysparams.c source matches the affected old #59 postimage
`a057fd177e1a8380c576ab9265681372ab8ef36ddba619bcf774240ddbfa2389`;
#83 candidate postimage is
`52aab722eb4bf8bf730f7a0d4e9b657f1a5b4d7571675ca2c100305ba51e1ec9`.
This is **affected-source baseline equivalence only**, not clean #59
full-product equivalence; earlier #68 media differences remain.
The historical forced-after-durable old/new comparison and unrelated
server crash are not reclassified.

## Real test sequence

Fresh same absolute isolated prefix per role on a private loopback-only
network namespace, untraced daemon, fixed actual Xvfb single-output
1280x800x24 (Wine 32 bpp), native xrandr before and after both PE probes.
Actual Win32 EnumDisplayDevices/EnumDisplaySettings select real
advertised 800x600 and 1280x800, 32-bpp, explicit 60 Hz modes. The first
replay failed before any partial-read witness in both PE32 roles because
actual initial current refresh was 0 while real advertised modes were
60 Hz. Frequency zero is unspecified; it must not be used as a filter
for the advertised modes. Both explicit modes are required and recorded.
Actual ChangeDisplaySettingsEx transitions to the first and verifies
exact width, height, depth, refresh and position. Restoration explicitly
requests the other advertised mode; it must return to the original
1280x800 geometry and 32-bpp depth/position, with 60 Hz or original
unspecified 0 only if initial refresh was actually 0. Raw Current must
exactly match the actual reported restored mode. This exception does not
permit missing 60 Hz advertisements, incorrect changed mode frequency,
or any refresh-round field/tail change. Failure to enumerate single
output or transition is explicitly not a pass.

For each ABI, two sequential real refresh rounds record live 148-byte
Current and Registry values from the actual Video0-linked source key.
In each record only a copied but inactive dmFormName marker (DM_FORMNAME
must be unset) is seeded, with distinct ABI/round/key marker, and a
known ignored-tail pattern. Registry additionally gets a known stale
position (DM_POSITION set). Seed readback is required. The precise test
entry point is the pinned Wine-private NtUserCallNoParam opcode 6,
DisplayModeChanged, the same backend-refresh control called by the
XRandR event handler. Exact source points:
`include/ntuser.h` enum;
`dlls/win32u/sysparams.c` dispatch -> display_mode_changed ->
update_display_cache(TRUE) -> update_display_devices;
`dlls/winex11.drv/display.c` X11DRV_UpdateDisplayDevices -> add_modes.
It is a deliberate targeted call, not a claimed physical display hotplug
or Windows-public API. The actual backend/add_modes debug trace must
appear inside each begin/end interval with the probe's *same Wine PID*.

Success requires fresh partial-read serialization: marker survives while
all 116 copied bytes match seed except source-proven corrected position;
tail must differ from the exact seeded ignored-tail bytes. Candidate
requires all 32 ignored bytes zero after each refresh, both values,
both rounds and both PE ABIs. Baseline may demonstrate nonzero ignored
tail but its automatic locals are undefined; a zero baseline is
`BASELINE_NONZERO_TAIL_NOT_REPRODUCED`, not a false red. Marker loss
(cold/host fallback), absent same-process actual trace, no-op retained
poison, legitimate field loss, incorrect Registry position and failed
public restoration all fail closed. Every raw record remains in bounded
synthetic log. Full-mode control is actual reported public transition /
restoration and intact field values; original product extracted test
separately proves explicit 148-byte full serialization unchanged.
No assertion that every arbitrary native display driver or compositor
uses this route.

Current/Registry source keys are **volatile** (REG_OPTION_VOLATILE).
Do not claim they're in persisted system.reg. Separate passive actual
durability gate requires two stable real win64 hives observations on
same daemon or independent natural release, with raw three hive hashes
and parser proof. No explicit flush. Cleanup occurs only after proof
where possible, is independently attributed to exact staged process /
lock, and does not count as natural shutdown. Unknown cleanup retains
case outside evidence and stops before path reuse.

## Tests and limitations

Local static source proof confirms opcode, actual backend route and
volatile key using exact preserved candidate source. Oracle tests use
synthetic positive baseline/candidate, candidate nonzero and
baseline-zero-not-reproduced; reject lost marker, stale tail, wrong PID,
missing actual backend trace, mode and restore changes, incorrect seed,
bogus topology, mismatched artifact metadata, malformed archive links, null candidate, wrong exact #83 seals and invalid inner size. Actual baseline and candidate
boot artifacts independently verified. This local environment does not
have a Windows cross compiler or Xvfb/Wine runtime. Host GCC syntax
check using the exact DEVMODEW and declaration surrogate passed, but the real PE
compile succeeded in the first replay; the fixture failed before a mode receipt. Corrected PE compile and actual runtime are pending and gated to hosted workflow.
No Wine rebuild, push, merge or native runtime by replay author.
