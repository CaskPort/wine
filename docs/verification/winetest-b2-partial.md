# B2 archived same-host diagnostic, not a baseline

The repaired pristine producer ec90e6d7b93be0590bf2c57b8c10f31ad4c56f84
run 51980739450/job 160716367240 successfully built pristine Wine and uploaded
the recovery package (17926603445). Strict B2 JUnit failed as designed because
the stock suite contains explicit skips. No complete bundle was uploaded and
attestation was skipped. Authentic incomplete ZIP 17927357234 is preserved:
PE32 11 suites, 149680 assertions, 31 failures, 96 skips; PE64 11 suites,
180888 assertions, 30 failures, 91 skips. Four prefix quiescence proofs
and cleanup are present for both ABI. Exact strict parser rejects
dinput:device8: incomplete XML for both ABI. XInput's missing controllers
account for 80 skips each, PE32 driver tests contain intentional WOW64 skips,
and layout/locale/window manager-specific conditions also remain.
No zero-skip complete baseline can be inferred from this run.

This separate push-only diagnostic seals the exact historical incomplete ZIP
and stock install archive against the immutable real failed producer,
successful build and recovery-upload steps, GitHub artifact metadata,
outer SHA-256, inner measured checksum and whole installed tree, pristine
source context, historical dependency/image and unchanged policy and four PE oracle bytes.
It also seals the existing #78 candidate from its normal successful PR build,
not a new build. No signing permission or attestation. No claim of complete
baseline, official equivalence or GE comparison.

On one runner, stock and candidate each run the exact original shared PE32
and PE64 winetest -J with identical hosted image, packages, Xorg dummy/fvwm,
Pulse, original strict runtime and all four quiescence proofs. The original
strict gate is unchanged: on an explicit incomplete-XML skip rejection only,
the separate report validator checks every raw start/end, direct child return,
raw test/fail/skip summary and XML counts, inventory, and lists the actual
skipped and failed rows and changed failure signatures by suite. Other failures,
missing reports, unknown cleanup, mutated install or oracle trees, wrong ABI,
or paired runtime environment drift fail closed. An observed missing failure signature is
not proof that the same assertion ran and recovered. Suites with skips
or reduced coverage are explicitly not comparable as complete. The diagnostic
always exits nonzero and publishes unsigned raw/partial evidence; a no-new-
failure subset cannot turn the overall B2 verdict green. No build, merge,
nightly, release, or product source modification.

## Producer environment drift is not a paired-host mismatch

Run 51989092608/job 160742908813 authenticated both exact packages (stock
inner SHA-256 6c9e4d32e887deab055ebf1b37a2d65e0dc26596f1bb19dd9c6fb31d78b2e36b),
but stopped before either executable lane at producer/replay environment
drift. Authentic evidence ZIP 17927779721 retained the current runner
environment, package seal and historical incomplete report. No new execution
or comparison was made. The exact original producer environment is in the
authenticated stock package, not in that failed replay artifact.

For this unsigned diagnostic only, historical producer image-version and
package-version/inventory differences are now recorded explicitly in a
producer environment delta. OS family, hosted runner class, exact runtime
policy and archive/architecture constraints remain mandatory. Both original
and new paired host environment inventories are retained. Current host
architecture is independently checked as x86_64/amd64. The same exact
current dependency list, image and policy, plus kernel/architecture snapshot,
must hold before and after every stock and candidate lane. Any intra-pair
drift fails closed; no comparison is made from such a pair. A diagnostic
result is never an original-baseline-match claim, signed baseline, or green
official comparison, even if the original producer environment happened to
match. The official signed-baseline verifier remains unchanged.

## Actual PE32 patched-stack abnormalities, retained as diagnostic red

Run 51990518022/job 160747429836 authenticated exact stock and candidate,
ran both PE32 lanes and stopped before PE64 at non-skip incomplete report
or missing skips. Authentic diagnostic artifact 17928782944, size 255784,
SHA-256 5ea954717e158ea9c093cbb95a5d4e7e02c02fc633a40e6141a1d0cf3a411641,
contains both PE32 raw/XML and four quiescence proofs and cleanup true.
Stock: 149685 summarized assertions, 31 failures, 96 skips; candidate:
148629 summarized assertions, 74 failures, 95 skips. These are incomplete
summary counters, not complete coverage. Three candidate suite red outcomes:

* dinput:force_feedback: raw signed process status -1073741819 (0xc0000005);
  no final assertion summary, XML declared zero tests/failures/skips,
  actual raw and XML contain the same emitted skip. Stock had the normal
  intentional WoW64 skip summary. The candidate access violation occurred
  after the emitted skip; root cause not established.
* win32u:d3dkmt: raw WAIT_TIMEOUT status 258 after 120 s; XML 120.008 s.
  Candidate reports only three summarized child assertions, versus 1250
  stock, and one raw/XML emitted failure not in the unfinished main summary.
* user32:msg: raw exit 34, 37305 bytes, and explicit excess-output marker;
  XML output overflow 36kB > 32kB, 34 failures versus stock two.

Other observed counts include dinput:dinput eight failures versus stock zero,
user32:input ten versus nine, win32u:win32u two versus zero. This compares
the entire candidate patched stack against pristine upstream, **not** the
isolated #78 patch; these observations do not attribute causality to #78.
The candidate pre/post environment snapshot was not completed by the
previous validator, so no completed same-host coverage comparison is claimed.

The unchanged official comparator still marks abnormal reports incomplete.
For unsigned diagnostic collection only, source-backed winetest
report_test_done status, WAIT_TIMEOUT and output overflow markers are now
independently verified against exact raw exit, seconds, bytes, corresponding
XML event and emitted raw/XML assertion identity multiset. Missing or partial
counters are admitted as *observed incomplete* only for a proven abnormal
suite; all unexplained mismatches fail. Such suites are never marked as
covered. The direct child exit is saved before parsing. This permits PE64
collection after PE32's abnormal results only when independent environment,
installed/oracle identity and actual prefix/process cleanup checks continue
to pass. Overall unsigned diagnostic always remains nonzero.
