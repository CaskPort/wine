# Focused #77 base versus #78 on existing archives

Diagnostic only. Prior genuine B2 PE32 pristine/patched-stack comparison
run 51990518022 found patched-stack dinput:force_feedback signed status
-1073741819 (0xc0000005), win32u:d3dkmt timeout 258 after 120.008 seconds
and user32:msg output overflow. It compared the entire patched stack
against pristine, not the isolated #78 delta. Historical red artifact
17928782944 is preserved. The subsequent full paired diagnostic (run
51992631176, artifact 17930323747) completed both ABIs and remains red;
it was unsigned and incomplete, not full B2 acceptance. Same-host PE64
candidate showed 344 user32:input failures (status 255, output overflow)
versus stock 9, plus dinput:joystick8 timeout 258 at 120.014 seconds.
Stock PE32 joystick8 itself crashed (0xc0000005); the earlier candidate
force_feedback crash and d3dkmt timeout did not recur in that pair. This
is observed variability, not an attribution to the isolated #78 delta.
Authenticated full-pair evidence outer SHA-256:
f6c0570c251b203ad9ee23a57730f6a5538d5918b5768d7a5a2c457c5874637a.

This narrower run compares normal PR #77 exact head
e68c2e92e578c27aaa168d58a0693e8e2fa18b2b against #78 exact child
28353592a47489addd5ce6479820f09f0c1ed20f, same stock PE32/64 oracles
from authenticated pristine package and exact current host and policy.
#77 standard build 51962479718/job160658667695 succeeded all mandatory
steps; merge c148c268b0dcbeedd952e5f405ad349898d76fda tree
2d256ad13a06caa20f0b13046eb2289c9225e742, patch tree
07a83b81eb168e04f0afe002089d9dcb20f2b1c5, parents 6412bf8… and e68c2e92….
Candidate 17921585565 and actual boot 17921083025 pinned;
boot 866 bytes outer SHA-256
f443e59472956cd999c3854992e8274e275fac915478227cbaba2989d0a4206d,
inner e667113e16ff393e4962ce83fdc09afab4b5614d1c64b6326ca6abc60816b87c
was independently verified from its original fresh two-ABI boot artifact.
#78 standard producer and boot pins are inherited unchanged. Each exact
archive seal verifies source/parents/trees, artifact provenance, outer
bytes, inner archive member length/hash and fresh PE32/64 boot. No build.

Fixed six focused suites: dinput:device8, dinput:dinput,
dinput:force_feedback, dinput:joystick8, win32u:d3dkmt and user32:input.
All six run in each ABI/package lane in one archive-only workflow. Full
embedded module inventories remain checked against original policy: complete
dinput and win32u lists, and user32 input and msg subtests present in its
larger list. Only the explicitly scoped diagnostic runner selects six suites;
no modification to official B2 code. Note the list constrains selection,
not the oracle's internal module execution order. The scope omits heavyweight user32:msg and other
earlier full-matrix suites; absence of reproduction in this shorter prefix
sequence does not disprove the historical red. Exact same host Xorg dummy,
fvwm, Pulse, fresh prefix, 120-second per-suite timeout, raw/JUnit
assertions, recorded process status/abnormal rows and cleanup proofs.
Every before/after snapshot and installed/oracle hash must match. Intentional
WoW64 skips, crash/timeout/overflow and coverage loss remain incomplete.
Output is focused unsigned evidence only, always nonzero, not full B2,
equivalence, merge or release approval. Source delta isolation can localize
a reproducible behavioral change to the two exact packages, but does not
alone prove a source-line cause or remove environmental confounders.

After both ABI no-debug pairs, only independently reproduced head
force_feedback access violation, joystick8 access violation/timeout or
d3dkmt timeout triggers a separate isolated one-suite trace, using +seh,
+dinput for joystick8 timeout (the actual driver debug channel), or +d3dkmt.
There is at most one trace per eligible suite and ABI, at most six traces
in total. user32:input (including timeout/overflow) never triggers a trace
in this workflow. Trace alters timing/output, so its status or counts are
never compared against no-debug lanes. The original 120-second per-suite
and 32 MiB log cap and mandatory cleanup remain; any unknown cleanup or
changed environment stops further work. The enclosing workflow runtime
budget is 90 minutes, job budget 180 minutes, allowing the extra suites
and bounded trace lanes without relaxing the individual suite deadline.
User32:msg overflow remains separate.

## Focus-only child-exit re-count diagnostic

First six-suite paired run 51996600745, job 160766799164 stopped after
both PE32 raw/XML files, before PE64, on `normal suite missing summary or
assertion coverage`. Preserve historical artifact 17930673754, outer
SHA-256 e32467ed2b8522048031920d55c0bc2598bd4fad594443872e9cfeff3dadabb7.
Head78 PE32 `user32:input` declared 63,132 assertions, 14 failures and
1 skip, but included 12 explicit failure rows and direct suite exit 12.
The raw child PID 01ec summary reported 2 failures, immediately followed
by `input.c:525:6.381 2 failures in child process`; final parent PID 01e4
summary included 12 failures. Thus the source explains the duplicate child
failure count, not an omitted/unproven assertion.

Pinned pristine oracle source 9375e13e1e0d25bed4aa7b3eaf318def8bcc74bd:
`include/wine/test.h` blob 0bc361ebf0ceec73e327c609cdcbac8842b64190
lines 696–728 (wait_child re-increments parent failures), 791–802 (summary
and exit, flaky report explicitly disabled); `dlls/user32/tests/input.c`
blob 7a352639a8998f9599031ac5af83869ea87ab4b2 wrapper sites 495/525;
`programs/winetest/main.c` blob 859ab87546bfa2b26afbf76b66324c20790b9731
lines 959–977 (sum all child/parent summaries), 983–1018 (emit assertion
patterns), 1034–1039 (compare suite exit to emitted count).

The separate `focus_observation.py` copies the exact B2 diagnostic parser
and only extends its normal failure-count mismatch handling for user32
input.c. Adjacent matching child summary and pinned wait site, unique
non-parent PID, positive exact count, all nonzero children matched, exact
aggregate arithmetic and final parent summary / direct exit are required.
Unrelated or ambiguous markers still fail, along with every original raw,
XML, cleanup and environment guard. The original declared 14, explicit 12,
status12 and matched child2 are recorded separately, never normalized to a
smaller total or promoted to complete. Original comparator, runtime,
partial.py, stock, archive and boot pins remain unchanged. Focus local
parser is restored on scope exit, even after exceptions. The source-backed
re-count remains explicitly incomplete; six-suite paired PE64 can run only
after the unchanged clean-host/tree/oracle controls succeed. Overall red
exit 2 remains mandatory, not an equivalence or official B2 claim.
