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
