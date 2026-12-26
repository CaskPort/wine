# X11 native owner relative motion (Stage2b diagnostic only)

Parent Stage2a `19a2316d5b10aca39edbd140c075ebbcd185dfa9`, real hosted run
51984304581. Both PE32/PE64 genuine external XTEST relative (-19,+13)
produced a verified owner TEST admission after the peer released its lease,
but the sink received no native raw motion. Wine A/B delivered exactly once.
Stage2a intentionally remained product-red.

Stage2b appends one patch to the exact Stage2a patchset. Existing raw client/core,
absolute motion, buttons and legacy routes remain unchanged. A separate owner
DELIVER request binds the authenticated full desktop window/thread,
generation/epoch/master and native connection serial to the checked fence. A
generation-local monotonically increasing sample counter rejects replays
without confusing two real events with the same X request serial. No fallback
delivery is attempted by the owner on rejection, or during peer ownership
transitions. An explicit foreground desktop/null guard excludes unrelated Wine
foreground state. The owner request is not a security boundary against an already
trusted native Wine driver or compromised X server.

Only explicitly registered RIDEV_INPUTSINK targets with a live full HWND on
the same input desktop and owned by the registering process are eligible. Each
uses the existing raw mouse formatter and raw queue with RIM_INPUTSINK. There
is no legacy message, cursor replay, or low-level hook route. The server
selected count means eligible targets, not observed receipt or allocation
success; actual PE observer evidence is mandatory. Delivery rejection consumes
no sample; accepted sample consumes sequence even on allocation failure. No
buttons, absolute or other desktops become supported. Ordinary raw queue
behavior is retained, including generic WM_INPUT timing bookkeeping.

The exact compiled extracted server fixture covers 41 controls, including
foreign/short handles, wrong desktop/master/epoch/generation/fence, active loan,
wrong foreground/default/foreign process, malformed target, same-X-serial
sequences vs replay, and actual raw payload code. Driver helper covers 10.
This is not a full Wine compile/runtime and is explicitly separated from it.
Source protocol generator is run at previous boundary (999) and after this
patch (1000, 64-byte request and 16-byte reply).

Real gate reuses the same private hosted Xorg, actual PE32/64 observers,
three signed relative XTEST stimuli and exact Stage1 cursor/no-replay checks.
Historical Stage1/Stage2a tests are preserved. New wire oracle requires one
accepted owner delivery for the native sample and one selected sink; neither
Wine phase may have an accepted owner delivery. Independent PE observer must
receive exactly one signed RIM_INPUTSINK motion each, and default/receiver are
excluded during native phase. No extra late motion; existing Wine A/B raw
and legacy geometry remain mandatory. Both historical sealed PE artifacts
were rejected by the new exact wire and observer gates; synthetic mutations
were tested separately and do not count as runtime success.

The workflow is a verification branch, not a product PR/release or authorization
to merge. It cannot prove X11 buttons, every hardware/touch/Wayland route or
unobserved focus races. No owner PC or personal files used.
