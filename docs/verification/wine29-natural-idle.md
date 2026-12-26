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


## First actual run and bounded log correction

Run 51999425153 is retained red. Its authenticated evidence artifact
17932053149 outer ZIP
(706,227 bytes, SHA256
`50157186f5b6ff8ab3f3cbf7628730166c161b462d7261e82335f7b686a1054d`)
records ordinary boot rc0, last bound sample 112.498 s from launch,
same owner PID 3069/start 7922, 11 remaining clients, and valid real
hives. No source crash was observed. Forced cleanup happened after
the bound; this is **not a natural release**. Foreground direct
PID3231 held exact lock, then the old raw 8 MiB foreground log limit
aborted before boot completed at freeze 1.979 s. Final raw server log
8,673,307 bytes (96,337 complete lines, digest
`5c5872e896f832b9da9022b5187f7d10001f1457dbb6febe89528f05eb5029f1`)
had exact start PID3231 and exiting PID3231 after forced cleanup only,
no internal shutdown marker or crash message. Its post-cleanup rc0
does not establish idle release.

Exact old server/request.c source invokes trace_request and trace_reply
when debug_level is nonzero. Thus `-d1` intentionally emits verbose
request/reply data; increasing the raw on-disk log cap is not needed.
The corrected foreground reader drains the pipe in 64 KiB chunks,
tracks full byte count and SHA256 within a finite 512 MiB processing
budget, and retains only exact complete lifecycle lines (starting
PID, shutting down, exiting PID) under a 64 KiB selected budget.
No raw foreground request trace is stored or uploaded. Long lines
are discarded only from lifecycle selection; the existing exact
source crash signature is scanned across chunk boundaries even on
long lines. Oversized processing/marker budgets or stream read errors
invalidate the receipt while the pipe continues draining until cleanup.
For positive startup-to-exit receipt, actual EOF is mandatory in
addition to original PID/lock/free/hive/rc0 and ordered lifecycle
conditions. Held samples have a partial transcript and explicitly
report EOF=false; no success inferred from incomplete log.

Separate selected bytes/counts/digests, crash marker, complete-line
and overlong-line counts, EOF and error are frozen before any cleanup.
The post-cleanup selected transcript/receipt is separate; it may
include forced exit markers that cannot enter the earlier frozen
verdict. Original 8 MiB ordinary/boot raw-log guard remains unchanged.
Tests recover exactly the two expected marker lines and raw digest
from the authenticated first-run trace, reject forced exit as idle,
exercise >8 MiB synthetic and real subprocess pipe drain, chunk-split
crash, incomplete/prefixed/overlong fake lifecycle records, and budget
failure. Hosted replay independently pins the prior run and artifact
metadata and exact outer seal, reruns that same small recorded trace
regression, and uploads only the resulting test receipt, not old raw
trace data. Actual corrected runtime pending.


## Second actual run: missing parent directory discriminator

Run 52000330008 / artifact 17932622159 (380,468 bytes, SHA256
`a7e9b3115316ce7164dc37ba30893cb1b3392c4bdff86a4c60b91275ff55712d`)
is also retained red. Both observations completed without log error or
observed crash, both Wine boot commands returned rc0. Ordinary lane
retained 11 staged clients and stable valid hives at 112.821 s; empty
foreground lane retained exactly two staged clients and none of the
three hives at 109.247 s. Its frozen stderr filter saw 23,976,638 raw
bytes and 272,632 complete lines, exactly the start marker, no EOF,
no source crash or shutdown marker. Both were forcibly cleaned only
after freeze. Exact foreground boot log contained three
`could not open working directory C:\windows\system32` messages;
ordinary contained none.

Concrete source-supported fixture fault: exact old raw
dlls/ntdll/unix/server.c blob `17848a112ccec93468557d229cfb1282dfa77a2a`
creates dosdevices, drive_c and the C/Z links in setup_config_dir,
before server_connect starts the server. Active casefold patch adds
set_case_insensitive on drive_c in this block without changing the
ordering. Exact old raw server/registry.c blob
`e71d02350b289b3a11ffa29b31ca6df93ddc4259` after selected Valve overlay
blob `3518906e38178bfd3dd2f97517f42c93219401ba` becomes
`9ee6eb946543ac956896fbed3bf9ec6df7e26019`: init_registry calls
mkdir("drive_c/windows",0777), creates system32/syswow64 only when that
succeeds. Starting a foreground server with an empty prefix but no
drive_c can make this call fail ENOENT; the subsequent client only
creates drive_c and links, not those missing Windows directories.
Actual extracted C block compiled and ran locally: empty parent yields
no directories, later drive_c alone cannot recover; minimal drive_c
present before the block yields all expected directories.

wineboot's start_services_process requests C:\windows\system32\services.exe
and that working directory; its Boolean return is ignored by wineboot
main before update_wineprefix. The exact INF Boot-start MountMgr driver
runs via winedevice; its patched DriverEntry starts the 30-second
registry saver. The actual cwd warnings and fewer staged clients are
consistent with incomplete service initialization; these facts do not
prove that specific service did not run, or that the original crash
had this cause. Previously only aggregate staged-client counts were
recorded; no exact service process names were retained.

One new lane only, same exact archive, foreground -f -d1 -p45, Wine
command, environment, bounded wait and stream guards. The sole fixture
change is an empty drive_c directory present before server start;
no dosdevices, no Windows subdirectory or registry file is created
by the diagnostic. Before Wine boot, require exact staged same-PID
lock and actual server-created Windows/system32/syswow64 directories,
and still no dosdevices/hives. Wine boot must do its ordinary own
client-side setup. Record pre/post directory state, cwd warning count,
and independently sampled staged-client PID/starttime with a fixed
allowlist of process comm labels (others are generic/unreadable);
not a claim of MountMgr execution. This is a minimal startup-order
control against the sealed prior ordinary and empty foreground,
not perfect ordinary bootstrap equivalence: the casefold ioctl can
differ when drive_c already contains subdirectories. No product patch.
Restoration of hives and service clients would support this fixture
mechanism, not establish historical fault causality; held servers are
still not idle exits. Actual new lane pending.
