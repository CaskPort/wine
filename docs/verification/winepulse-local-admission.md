# WinePulse local admission accounting: isolated candidate only

**Scope:** This is a staged candidate for the local admission invariant,
not a fix or new green verdict for #65 terminal playback. No full Wine
build, PE runtime, release, merge or real-device result has been produced
by this source-only stage.

## Exact source and strict apply

Base producer commit `1e32350341d72d95cfe0eae9c074a612bc86b9b9`
(run 51630307158, sealed candidate previously observed PE32/64 startup).
The downloaded producer source tar SHA-256 is
`8a388f70a4ee10f8157296ba4ad5a0f803df376a0db6637f7097a71a57b20bea`;
its entire reconstructed Git tree is
`eecc4c276b61a0f46da51d1b03cb61a77989f6c6`, patches subtree
`a80f39b5a7ad488baf69ef44944bb4a66811fb94`. The current audio diagnostic
branch is separate; no diagnostic red is overwritten. The new feature
is appended after every existing patchset that modifies pulse.c,
depends on valve-audio, ge-ds5-haptic and ge-video-rework, and touches
one render-timer expression only. No direct Wine source commit.

Strict cumulative dry-run and actual apply both passed for all 107
enabled patchsets / 659 .patch files from the exact producer archive's
637 touched paths (489 present, 148 additions/absent candidates).
The first sparse extraction omitted binary diff-only paths and failed
before the candidate; extraction was corrected to include both
diff --git paths and all ---/+++ paths, then restarted from pristine.
This is a full **patch series** apply on exact touched-source input,
not a full Wine compilation. Applied candidate pulse.c SHA-256
`6c7be10e860b2c93065b760a22e58b8ef14f1e5e0ed3e17a43e26320cde4d317`,
original applied source (after reverse of candidate only)
`8f472b3356118fd97d661b91fffb9a0e8755c10f4fa8640f800e81ee7b219f95`.
waveform.c remains
`6e33bb09d4d224c74dd950f8a5b5c4e56d9dc550b327f554292223ac6d6223d9`.
Repository series lint passed.

## Deterministic actual-source verification

Run after strict application (candidate build tree unchanged by test):

```bash
python3 -B scripts/tests/winepulse-admission/verify.py .
```

The verifier pins the actual candidate and original applied source,
reverses only the candidate in a private temporary copy, and compiles
extracted actual pulse_write, pulse_get_position, timer render branch,
pulse_stop, pulse_reset, WOD_MarkDoneHeaders and S16 volume macro.
Transport and device functions are stubs (unity-volume write forwarding);
external consumed bytes are model facts, not an observed PA sink.

| Model case | Original logical result | Admission candidate |
|---|---|---|
| PA writable zero, app 1920 bytes pending | 1920 retired, header done despite 0 accepted | 0 retired, header pending |
| Only 960/3840 admitted across two periods | 3840 retired, header done | 960 retired, header pending |
| Staged remainder accepted | — | eventually 3840 retired/header done |
| PA accepted but not rendered | early completion | still early, unresolved |
| PA write failed | early completion | still early, unresolved |
| Positive admitted and rendered data | done | done |

Candidate saturation prevents unsigned underflow if the old state has
pa_held_bytes > held_bytes (does not reconstruct already lost samples).
Haptic dispatch is unchanged; only the non-haptic nominal advance
branch is affected, tested with a haptic-call stub. Exact existing
Stop corks without draining, retains pending data, repeat Stop returns
S_FALSE; Reset rejects running or locked then flushes and resets.
These are extracted source controls, not actual WinMM Pause/Reset
runtime claims. The actual S16 in-place volume macro scales 10000 →
5000 → 2500 on repeated 0.5 gain; retrying failed write_buffer blindly
would be incorrect. No change to write_buffer, error semantics,
resampler, global server configuration or explicit Stop/Pause/Reset.

The admission cap is an invariant on **local pending data**, not a
host consumption clock. It delays ring-space return under real PA
backpressure; test actual continuous playback, starvation recovery and
rate transitions before promotion. A backend which never becomes
writable may keep a local buffer pending; an explicit Reset must still
discard it as before. Handling disconnected/failed streams and
volume-safe failed-write recovery is deliberately not part of this
candidate.

## Historical terminal evidence and next gate

Run 51973309975 artifact 17922305398 ZIP SHA-256
`fa56b9263a484e8e57be8633e2dc6451fc9a3cc2caf201af2434ca355baa8636`.
Native variable close exact, actual drain then disconnect after ~30ms.
Both traced PE CLOSE lanes exact, PE32 HOLD tail720 and PE64 HOLD exact;
all PE logical clocks reached 576000 but exact PA object identity was
unproven. Compared with earlier untraced strict PE CLOSE/PRIME failures,
heavy instrumentation changes timing. Therefore no product attribution
or terminal correctness claim follows. Historical red remains.

## Host build and low-interference native/PE regression plan (not launched)

1. Separate diagnostic-only branch based directly on the exact sealed
   producer (not the moving audio diagnostic branch). Stage this feature,
   definition, docs and source controls. A later reviewed build workflow
   is restricted to one exact parent/branch and exact changed file list,
   contents read only, no master/develop or release writes. Do not
   open a PR prematurely or trigger a full build while a slot is busy.
2. Reuse the producer's Ubuntu 24.04 build dependencies and exact
   WOW64 configure (`--prefix=/usr --enable-archs=i386,x86_64 --with-wayland`),
   strict full apply, source hash and verifier before compilation,
   `./tools/make_requests`, configure, make, stage into a private
   DESTDIR, hash and seal installed Wine loader/server/winepulse.so
   and both PE startup controls. Candidate artifact explicitly
   unverified, no release. Original producer archive serves as baseline;
   no second baseline full build. Separate same-configuration runtime
   comparison with exact archive provenance and fresh private prefixes.
3. No LD_PRELOAD or verbose Wine traces for the primary actual runtime.
   Use an isolated native Pulse daemon private socket, one S16LE
   stereo 48000 Hz null sink/monitor, actual module argument and exact
   playback/recorder route, configured trivial method and no-rewind
   control to isolate known host effects. Retain strict original audio
   oracle and original 3-second stimulus for native direct-drain and
   both ABI CLOSE/HOLD/PRIME control lanes. Original failures remain red;
   candidate success cannot imply broader real device correctness.
4. Low-interference host **backpressure control**: use a separate
   sufficiently long deterministic numbered PCM payload, native
   libpulse player and private sink suspend/resume (pactl; verify actual
   sink SUSPENDED and later RUNNING). Use an event/pipe milestone to
   activate suspend after exact route establishment; native player
   records actual writable capacity reaching zero while input bytes
   remain and no drain callback reached, then resumes and drains
   the whole payload; bounded deadline, no arbitrary product sleep
   or external audio device. Record actual success/false positive
   conditions, capture bytes, exact route and counts only. If native
   control does not exhaust writable capacity or resumes/captures
   incorrectly, the backpressure experiment is inconclusive.
5. Compare baseline/candidate PE32/64 with same native-proven suspension
   configuration and long-header/no-overlap numbered stream:
   report actual waveOutWrite/WHDR_DONE/close and capture all payload,
   resume promptly after bounded observation, one monotonic
   waveOutGetPosition sequence with no verbose traces, no arbitrary
   retry/sleep in product. Multiple queued small/large buffers,
   continuous write, and actual waveOutPause/Restart and Reset tests
   must preserve pause, ordered completion, discard semantics,
   recovery and exact normal waveform. Separate rate-transition lane
   and haptic route regression before promotion. Any early completion,
   lost/unordered samples, stuck buffer after resumed sink, unsupported
   feature or uncertain route is explicitly not verified.
6. Suspension demonstrates host starvation/recovery but not exact
   Wine-local admission by itself: PA may have accepted data while
   sink suspended (the unresolved accepted-not-consumed case).
   Do not claim it proves the admission invariant in the actual Wine
   binary without an exact source-specific queue witness. Previous
   interposer failed PE identity and perturbed timing; do not replay
   it or invent a PA server read index. The shared-source extracted
   model is the bounded direct admission proof; an actual targeted
   test-only source-side trace/injection may be considered separately
   if needed, with uninstrumented build/runtime evidence preserved.
   No promotion if terminal red or untested safety-critical regression
   remains. No product Stop/Reset drain, global PA resampler switch,
   or fixed sleep.

## Staged hosted workflow and bounded actual fixture

The branch-only workflow `.github/workflows/wine68-audio-admission.yml`
is now prepared but not launched. It requires the exact producer root
and patch tree, exact candidate patch tree, source diff scope and all
17 test fixture pins before execution. One full WOW64 build only,
with producer dependencies/configure, independent source-model gate
before compilation, then install/package an **unverified** archive.
The same installed loader/server/winepulse hashes are checked before
and after actual runtime; no second build, heavy interposer, verbose
Wine logging or release. Runtime failure stays a separate failure
from source-model success and archive creation. Evidence files have
strict allowlist and size bound; PCM, prefixes, raw process details
and debug logs remain private runner-local.

The actual runtime fixture has eight old-oracle normal rows (native
fixed/variable cold and PE32/64 close, hold, prime). In addition,
native force explicitly opens a private S16LE/48k PA stream, receives
an automated GO from the harness only after the private null sink
reports SUSPENDED, pre-fills while corked, then observes actual zero
writable bytes with input remaining before host resumes. A successful
drain callback and exact active sample sequence are mandatory. Only
then are PE32 and PE64 forced-suspension rows eligible. The host holds
the private sink beyond the 3s payload solely as a bounded diagnostic
stimulus; PE fixture records WHDR_DONE before resume and must remain
pending, then complete with all ordered payload after resume. No
user interaction or product wait added. Wine waveOutGetPosition's
played_frames is render-client submission accounting, not PA
admission or physical consumption; the recorded position is only a
bounded logical counter, never used to infer an exact host queue.

The other six PE rows test Pause/Restart (cork witness and no logical
position change while paused, exact active sequence and observed
silence gap), Reset while the old header is incomplete (old ordered
partial prefix, reset flags/position, exact renewed data and no stale
tail after the renewed marker), and a same-process/same-prefix 44.1k
then 48k stream reopen. Native 44.1k reference must produce exactly
48000 active frames before either rate-transition row is eligible; the
PE output is compared byte-for-byte to the native reference followed
by the second original 48k sequence. This is a stream-reopen rate
transition, not an in-flight device sample-rate-change test. Forced,
pause/reset/rate stimuli contain no all-zero frames, so discarding
only all-zero intermission samples cannot hide a dropped expected
frame; exact active bytes, ordering/counts and prerequisites are
required. Existing original strict oracle is unchanged for the
historical normal rows. All gates can fail truthfully; none substitute
for a direct Wine-local PA admission witness. Haptic hardware and
in-flight dynamic rate changes remain unverified release blockers as
appropriate. The local native-gate strict compilation against official
v16.1 headers and installed libpulse succeeded; phase/active sequence
and inherited fixture unit controls passed. MinGW PE compilation and
real Pulse runtime require the hosted run.
