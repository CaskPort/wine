# #29 no-request release versus explicit idle-policy server exit

Historical red 51638564123 / artifact 17789946377 (SHA256
`4b13e24eb209a2d7be09ba03c99482521c45ffe1bc15ea83650e49bba7064ad8`)
has the source SIGSEGV-handler string in all four original boot logs.
The two unflushed cases lacked all three hives even after the old
session-end/kill/force command, while two explicit flush controls had
hives. No faulting PC, native stack, original server PID/lock identity
or actual signal sender was retained. The earlier trace toggle, periodic
publication and forced-after-durable comparison did not reproduce that
crash. #83’s corrected actual display-mode and hive witness is a
separate success; it did not test natural shutdown. No product patch
for the historical crash is justified by this evidence.

The old and new original source merges have identical raw server/process.c
(blob `a86d588259d3cc046a0f97268082c14753c4f2bf`) and server/main.c
(blob `46419a09cb44cc3dcd7fa620f1e99a8b9a853da4`). Both exact files
were retrieved. Locally applying the actual Valve runtime-server patch
(blob `3518906e38178bfd3dd2f97517f42c93219401ba`) and active GE 0037
process patch (blob `9551a338cc28dd84d1bd2285001f8d4a99c658a4`)
with literal file selection produced server/process.c
`f3baa03be5c5766b9a03711dc4429d1f0fdf7f8b` and server/main.c
`7f6912bc01bcf23d7ea67fafffbda0a89a8ffac2`.
Process death or make_process_system schedules shutdown only when
user_processes reaches zero, no shutdown already started and persistence
is not infinite. A new user process cancels that pending timeout. The
Valve applied default timeout is **0**, not the adjacent stale 3-second
comment. The parsed `-p45` explicitly sets a finite 45-second delay
(negative relative ticks). On timer callback the server signals its
system process shutdown event, schedules a two-second second stage and
a four-second close; the second stage can internally kill all remaining
processes. Source request.c close_socket_timeout calls flush_registry
before exit(0). This is a server idle-policy route, not a promise that
every Windows process voluntarily exits or that each registered branch
is synchronously published. The earlier exact mountmgr 30-second
asynchronous saving contract is unchanged.

## New archive-only witness

Add-only diagnostic child of exact #83 diagnostic head
`0e93b5a8355dddb3243aea9983cb201cfd7fca02` / tree
`e423d84a2f57142c17935c572c1c7db04d36bd42`. Exact old #68 normal
producer archive 17658396706, source merge 4656c10125e51322945ac11eee74bf42f91806e8,
normal run 51321214284, same-package normal boot proof retained. The
same artifact is re-extracted into a clean disposable path for each
lane. No Wine build, no product source change, no new owner data,
network shares, real devices or user prompts. Actual hosted runner
only, private loopback-only namespace, Xvfb, no strace/core dump.

- Ordinary lane: fresh nonexistent prefix, no prior server process.
  Run wineboot.exe --init alone (180s cap). After the direct invocation
  returns, observe for up to 100s, with no further Wine client, server
  command, external signal, session-end or explicit registry flush.
  Exact untraced same PID/starttime/F_GETLK ownership continuity and
  no-process independent free lock plus two identical valid real hives
  count as a no-request release observation, **server exit code unknown**.
  This is not a complete repeat of the original additional probes/exports.
- Separate foreground idle45 lane: empty isolated directory only,
  start the same authenticated staged wineserver with `-f -d1 -p45`.
  Wait for exact direct-child lock owner and owned socket metadata,
  without connecting a new client. Invoke the same wineboot command,
  require original direct-child PID identity through observation, then
  same bounded no-request wait. A positive exit additionally requires
  the direct child’s actual rc0, exact same-PID start and exit debug
  markers, one ordered internal shutdown marker, two stable valid
  raw hives and independent no-process free lock. It intentionally
  changes launch/timing and is not ordinary boot equivalence.

Held/valid at bound is a useful negative observation, **not** an idle
exit. Missing hives, unknown/replaced owner, failed boot, crash marker,
incomplete trace/exit receipt or partial release never count as success.
No signals or cleanup Wine process before the frozen evidence, which
includes exact raw hive hashes, independently parsed Win64 architecture
and separate copies of boot/server logs. Exact-prefix forced cleanup
may occur only afterward, separately reported and never promoted to
either release status. Unknown cleanup stops before next lane. Report
old historical red independently, no assertion about a historical crash
cause even if the new diagnostic succeeds.

Local oracle tests exercise distinct route labels, wrong PID/start,
unknown or resumed owners, live clients, missing/changed hives, crash
marker, wrong rc, missing/duplicate/out-of-order server trace, wrong
lane and actual-source guards. Actual hosted run pending.
