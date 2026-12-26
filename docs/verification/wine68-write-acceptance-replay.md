# WinePulse write acceptance, exact normal PR build replay

This is a verification-only child of draft product PR #86 head
`2d93dcba1273d2488aef4e5a4670921b3af7f7da`, tree
`f280e6f42b6b1ecc9c47d03e5083ba787255cc1d`, direct base
`a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b`. The ordinary hosted WOW64
build is run 52003536815. The replay does not rebuild Wine, change product
patches, start production sync, release, or merge.

Do not publish this replay with missing producer configuration. The pins
file intentionally requires metadata from the completed normal PR build,
exact synthetic merge SHA/tree/ordered parents, exact job/workflow IDs,
candidate and same-build boot artifact IDs/sizes/outer SHA256/expiry, and
independently authenticated inner archive SHA256. The producer standard build
and boot were successful. The candidate outer ZIP digest and size are fixed.
No independent inner byte count was available before replay, so only that
field is null: all extracted members are bounded and the inner SHA256 is
mandatory. The actual inner byte count is recorded after rehashing the exact
archive. All other null pins fail closed before downloading or running a candidate.

Producer merge `341d059a3ee96013da49fb53f7b81f760d22b2be`, job
160789131753, candidate 17935941605 and boot 17936330857 are pinned.
The independently downloaded 861-byte boot ZIP hash and both fresh PE receipts
match the inner SHA256 `d5d7a8cbc0a2d7d975c0b4ebcd862f4c412955a13d979efc72a27a161b92ac38`.

The replay checks the complete 108 patchsets/659 files against the exact
product tree, executes source-extracted old-red/new-pass native x86-64
controls with actual libpulse 16.1 on an intentionally unconnected stream
(BADSTATE), and native i386 source controls with a separate `-m32` build.
This tests actual validation return values, not natural Wine write failure
or physical playback. The original normal producer boot and a new fresh
PE32/64 boot authenticate the exact same inner archive. Each actual fixture
uses the exact mapped winepulse.so in an isolated virtual sink/monitor.

Actual runtime loops use the independently pinned historical fixture tree
`4f4e6e6deaef1751da74018e8c3fd0ba30f0e3d2`; its product patches are never
applied. Their source hashes are checked before building the standalone
PE32 and PE64 observers. The runtime inventory is:

- Nonforced WinMM single header, same-header 200 ms guard, two headers
  (6 PE and 2 native controls), including exact callback and PCM oracles.
- Forced Pause/prewarm WinMM event and function single-header, guarded
  single/two headers (8 PE and 2 native controls).
- Direct WASAPI immediate Stop/Reset and independent monitor-hold (4 PE,
  2 native controls), preserving logical clock and real receipt distinction.
- Independent native rate reference and both PE pause, reset and rate
  transitions (6 PE, 1 native), without dependence on native force leading
  loss. Prior fixture logical behavior and exact sample checks retained.
- Two actual WASAPI nonunity stream-volume monitor-hold lanes, generated
  from the pinned direct WASAPI fixture by exact replacements, with public
  IAudioStreamVolume channel count/set/get readback 0.5 left / 0.25 right.
  Input hash unchanged; independent expected scaled signed-16 PCM hash
  `e6f2ca95158bef2ae790e0bf0f263d83b41c6cd2e422fae624835c91f28384ac`
  and no fully zero stereo frames. Exact output is required, not tolerance,
  cropping or an endpoint volume preference. This exercises candidate
  nonunity scratch path on successful writes, not an injected fault in PE.

Past authentic immediate terminal failures remain preserved separately from
new observations: run 51992360827 artifact 17932860165 SHA256
`29cb04744d2d113568f0ea1f93e700bb0a9cfb9383e6170853f02d6160068e98`.
The wrapper reports missing/incomplete and old expected-red cases explicitly
without upgrading a failing lane to PASS. Even a new exact result is not
proof that the previously reported terminal-clock bug is repaired. Every
lane runs independently when safe and with its specific native reference;
unknown cleanup stops further lanes. All logs retain actual failures. A
known expected-red still produces a nonzero replay job conclusion. No actual
new product runtime was performed when this template was staged.
