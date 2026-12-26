# Wine #30: isolated B2 pristine producer (diagnostic)

Do not merge or schedule this diagnostic branch. It is based on the exact
unmerged comparison-only #80 commit
045d9e213e7520e90074bda53693c066314c87dd (tree
00f36b5bc74829f7eaf5a90d15bf1a1ff31aa962). The existing comparator at
scripts/compare-winetest.py is unchanged (Git blob
8c8b272c2e48303500b3408e16b20ede2e202fcc).
The workflow requires the exact single parent plus only these additions.
No release, nightly, Wine source edit, protected branch, or baseline-record
policy is changed.

Pristine upstream: WineHQ commit 9375e13e1e0d25bed4aa7b3eaf318def8bcc74bd,
tree d7b6571c0ca8736590d5d74e84922d2b3ce32201, exact 12,492 upstream-owned
files/modes/blobs match #59's upstream source. Codeload SHA-256
6d3e6eb73c50318f516d559bc47bfb30226fceaba43e63a8154522fc63368260.
Official WineHQ pipeline 81565 was successful at the same commit but Linux
install job 332525 and winetest job 332527 archives have expired; the daily
test jobs do not emit JUnit. No equivalent pristine artifact/report was
available; one fresh stock build is necessary.

The first job checks checkout/archived source identity, runs the existing
#80 synthetic comparator tests and local controls, then builds untouched
Wine in a separate build directory with the same WOW64 arch configuration.
Both upstream winetest.exe binaries are extracted/copied as the common
PE32/PE64 oracle. No shared patched ccache or patch application. Exact
WineHQ-style Xorg dummy/fvwm with fixed 1280x720/96dpi/24-bit/XTEST,
separate private X authority, isolated PulseAudio null sink, fresh private
HOME/prefix per ABI, and explicit boot probe/registry-hive persistence.
Gecko/Mono disabled identically. Record complete package-version/image
witness and runtime/loader/oracle identities.

Actual winetest uses -e -q -J, fixed module filters user32:input user32:msg
dinput xinput1_3 win32u, expected 11 START_TEST suites. Before test, -x
extracts exact four module resources and --list confirms fixed inventory.
A single -q preserves successful raw result logs (double -q can suppress
them); explicit mute threshold INT_MAX avoids silently omitted skip lines.
Require raw starts/ends and exact aggregate assertion/skip/failure counts,
exit 0/3 matching emitted outcomes, no muted skips, and known clean owned
Wine process groups and Xorg/fvwm/audio shutdown. Skips, missing or zero
assertions, timeouts, overflow, malformed/inconsistent reports and unknown
cleanup make the diagnostic red. Marked-flaky failures are separately
recorded from raw counts; increase is not accepted by the replay gate.

Only complete observations become the fixed-layout, checksum-verified
baseline.tar.gz plus shared PE oracle and boot probes. A fresh second job
has OIDC and attestation write, re-checks exact workflow/parent scope and
artifact digest, validates the sealed tar and data without executing any
Wine binaries or archive code, then uses pinned actions/attest
1e69f48acb82d1966a394da916b4c1698aa569d6 (v4) with explicit subject name and
SHA-256, no registry or storage record. Build/runtime job has no write
permissions/credentials persisted. If the stock tests skip or fail setup,
only bounded incomplete evidence is uploaded, there is no signed usable
baseline. Real attestation entitlement not yet tested; unsupported gh or
permissions fails closed, never downgrades to unsigned evidence.

A follow-up no-build consumer will independently verify signed certificate
source/workflow digest, repo ID, exact Actions run + attempt, job IDs, upload
witness, archive metadata and digest, and bundle source/tree/env/oracle/raw
XML. It will reuse an exact already-built #78 archive and its PE32/PE64
boot receipt as candidate; no repeat build. Same upstream oracle binaries,
runtime environment and complete evidence required. No GE reference has
been requested/verified. Raw incomplete or unavailable baseline stays red,
and no genuine nightly B2 gate is claimed until reviewed CODEOWNERS/ruleset
protection, exact matching producer/consumer runs, and the separate C1/C1W
known-bug fixtures are demonstrated.

Local policy-only tests and syntax checks are not Wine runtime or signed
attestation evidence. No hosted producer has been started at preparation.

Primary references:
- https://gitlab.winehq.org/wine/wine/-/pipelines/81565
- https://github.com/wine-mirror/wine/tree/9375e13e1e0d25bed4aa7b3eaf318def8bcc74bd/tools/gitlab
- https://cli.github.com/manual/gh_attestation_verify
- https://github.com/actions/attest/tree/1e69f48acb82d1966a394da916b4c1698aa569d6
