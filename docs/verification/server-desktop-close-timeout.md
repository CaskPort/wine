# Initialize the default desktop idle close timeout

Independent product candidate on clean Wine #59 base
6412bf8f4074ee229683e0c9d69ae3b42361cbda, tree
c7ac6b754f608496c0cd046ba1466c7402d0e3a0, patch tree
f2bbc8d82bea734db74cfd564c3e0954df97ba10. The standalone
server-desktop-close-timeout patchset depends on valve-runtime-server
and applies last. Only the added local desktop scalar is initialized;
no media, window-input, registry format, service, process shutdown or
workflow modification.

## Actual source defect

Exact old #68 merge 4656c10125e51322945ac11eee74bf42f91806e8
and clean #59 have identical raw server/winstation.c
e2aad1edeb1f9f15d47bc8aac5891ee298cab702, server/object.c
d167a84dc32990313e6c52784a4f33948e1dc19c, server/user.h
3e4523b518e6d1ba73cb9df8c2c4a122fadbed98, server/file.h
e00c5bb764d2da72742eee5a824f338cf6468793, server/fd.c
f87de4af61b42e9aded99b92aecde8294affbc09, win32u/winstation.c
3c55a80c5e1b18de126c67003355ff534797e928 and Valve runtime-server
patch 3518906e38178bfd3dd2f97517f42c93219401ba.

The Valve patch changes the desktop idle-close scheduling argument
from upstream's fixed -TICKS_PER_SEC to the new
desktop->close_timeout_val, with an optional setter. However
desktop_init initializes close_timeout to NULL without initializing
close_timeout_val. All real desktop objects use desktop_ops.init;
named and unnamed object creation initializes only newly allocated
objects, and reopening an existing named desktop returns it before
the initializer, retaining explicit configuration.

alloc_object uses mem_alloc; the latter calls mark_block_uninitialized
which explicitly fills all bytes with 0x55, even without Valgrind.
timeout_t is a signed 64-bit value. The untreated field therefore
contains 0x5555555555555555, a positive absolute tick deadline far
in the future. timeout_to_abstime leaves positive values unchanged;
negative values are relative monotonic ticks. TICKS_PER_SEC is
10,000,000, so the original -TICKS_PER_SEC corresponds to a relative
one-second default. This is a deterministic source defect, not just
a suspected malloc pattern.

When a non-system desktop user leaves, remove_desktop_user schedules
only when the remaining users equal the top-window manager's running
threads and no pending close exists. Addition of a new non-system
user cancels the pending timeout. A timeout callback unlinks the
desktop's name and posts WM_CLOSE to its owner. Explorer's desktop
message handler responds with PostQuitMessage, allowing its normal
message loop teardown. No owner, other desktop users, or an already
pending close do not schedule a new timer. Server shutdown after the
last **user process** is a separate state machine, and system services
can remain alive before it starts.

Restore the upstream one-second default adjacent to initialization
of close_timeout, retaining the explicit private index1000 setter
(SetUserObjectInformation / NtUserSetObjectInformation) and its
milliseconds-to-negative-relative-ticks conversion. Explicit zero
remains an immediate timeout. No setter invocation is introduced for
existing desktop objects, no timer is cancelled or reset by the patch.

Fully series-applied old server/winstation.c SHA256
ad1b0cf08ffd368ccf4700d5d79b5652600149171cf843ee596ec763cf8404d4;
candidate SHA256
a23305590b4bd1ade4ead648e7446e852ec78f65a580ba2582e62f287c036e80.
Exact applied postimage differs by one assignment only.

## Prior receipts and limits

Historical 51638564123 used a fresh nonexistent prefix, same
wineboot.exe --init and isolated environment as ordinary control,
then two PE probes, three registry exports, optional explicit flush,
and old wineboot --end-session --kill --shutdown --force plus
wineserver -w. The original script's ordinary subprocess stdout
file was also inherited as daemon stderr; crash marker in boot.log
is not timestamped and cannot establish it occurred before the direct
boot returned. Four original logs include the marker; both primary
unflushed cases lacked all hives. Their explicit-flush controls did
not. No fault PC, stack or exact server PID was captured. This is not
the later foreground empty-prefix defect.

The empty foreground startup control ran with no drive_c before
server initialization, retained only two clients and no hives. Its
actual missing Windows directories were corrected separately by
creating only drive_c before server start; run 52001709091 authenticated
artifact 17932951390 SHA256
e80ca8d2837dc74edd6145e0997d1a036b061ef0068f530a1ed145eca109a83e
demonstrated server-created directories, zero cwd errors, 11 real
clients including explorer/services/winedevice, and three durable hives.
It still held the same daemon after 100s observation and forced cleanup
after freeze. Prior ordinary lane also held. These are not natural
shutdown successes, and the new desktop timeout defect is not
established as the cause of the historical SIGSEGV or all held clients.

## Validation

Local complete strict cumulative git-apply dry-run and application:
baseline 106 patchsets / 649 files, candidate 107 / 650; no merge
conflict, lint-series clean. The actual affected function's extracted
initializer, exact allocation poison, timeout conversion, add-cancel,
remove-schedule, optional setter and close callback are compiled with
GCC pattern initialization in a small isolated C harness using
surrogate objects/queue/notification services. Run:

    python3 scripts/tests/test-desktop-close-timeout.py /path/to/applied-old --expect-red
    python3 scripts/tests/test-desktop-close-timeout.py /path/to/applied-candidate

Old: 11 controls pass and exactly 3 intended failures (default value,
default schedule and a second freshly allocated independent desktop).
Candidate: 14/14 pass, including explicit five-second and immediate
zero, new user cancels pending close, unrelated flags preserve
configuration, system-user exclusion, other-user/no-owner/pending
controls, and close callback signals WM_CLOSE rather than process kill.
Source assertions guard object allocator/reopen and type/conversion
contracts; this is not full Wine runtime.

Proposed actual hosted validation after the standard candidate build:
use a disposable named real virtual desktop, actual explorer manager,
and a tiny PE child which creates a real window on that desktop, waits
for a bounded receipt then exits normally. Independently observe the
same staged, exact desktop-owner PID/start-time and exact child's normal
exit; observe spontaneous owner closure after the last child using normal
message-loop semantics. No external WM_CLOSE, forced process termination,
session-end, or artificial source mutation before the frozen receipt.
Compare old affected-source archive and new candidate; separate explicit
index1000 delay controls (for example 2500 ms and 0) to prove overrides
are still honored. A successful desktop close does not establish global
server idle exit if unrelated user processes remain. Any still-held,
unknown-owner or missing timing receipt remains separate. No runtime,
Wine build or publication was performed by local source test author.
