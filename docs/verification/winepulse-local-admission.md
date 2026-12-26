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

## Actual admission candidate build and runtime: 51976545055

[Run 51976545055](https://github.com/CaskPort/wine/actions/runs/51976545055)
built, installed, sealed and executed the exact admission candidate.
Artifact 17925757801 (521240809-byte outer ZIP) SHA-256
`afb8e0dab67cf0b67449934add0e5c18a51028c6d29d9a7bd1774b5f38f7125c`;
inner archive SHA-256
`bd39409da265d443113c3107a2d17e8bd0158a0604aa736ab39d4c33e7c0d521`.
Source commit `1e59d1c794f11afc6cb6406482bc66b2d1f71685`,
patches tree `9347759230e735bd6161db346c60737b873829d7`.
The independent source model and full apply passed; actual runtime
remained red. Evidence ZIP artifact 17925214079 (22871 bytes)
SHA-256 `53c07fb8b8c46da98f48c9276004a923dc7a62a3713fb4f318e48a5ac7a6e8e0`.
Installed binary hashes remained unchanged after the runtime gate.

Five of 18 strict passes, 11 failures and two explicitly not run
(native prerequisite failed). All measured PE prefixes quiesced.
The normal same-rate no-rewind/trivial rows were:

| Lane | Result | Actual bad/tail frames |
|---|---|---:|
| Native fixed close | exact | 0 |
| Native variable close | exact | 0 |
| PE32 close | red | 720 |
| PE32 hold | exact | 0 |
| PE32 prime | red | 720 |
| PE64 close | red | 480 |
| PE64 hold | red | 240 |
| PE64 prime | exact | 0 |

The native force lane verified actual SUSPENDED state and PA writable
exhaustion (6720 of 576000 bytes submitted, 569280 remaining), then
resumed, submitted all 576000 bytes and observed successful drain.
It nevertheless captured only 143280 of 144000 active frames, zero
internal silence, so both PE force lanes were correctly skipped. The
lost 720 frames are **leading**, not a tail: regenerate exact input
`signal(144000,11)` SHA-256
`3b7f1224f2f4077f43293ae63fb332cb710437eea9bcdffe80223c1863e4a453`.
The actual active SHA-256
`bb86d13f1cc3bcaec6f42e7092cd40ecc6947d2000145957c0dfd78dfb1102b4`
equals the exact input suffix after removing 720 leading frames; the
same-length prefix hash
`fb17db1d92de54b2a1f18ede17c63e0a52a4540221f2d559d0f5a4c7cb42cfeb`
does not match. This is verified source/receipt hash comparison, not
a claim to possess raw PCM. Likewise the two Pause rows' identical
active SHA-256
`e8928f5832d87f09112906c0b23ea2dfee546c234987aef4e914e1087af1ada3`
equals the exact 143760-frame input prefix (missing 240 tail frames);
both logical pause positions stayed 12000 and resumed to 144000.
Neither is a passing runtime gate.

Reset PE32/64 logical before/after 12000/0 and renewed logical
completion 48000; exact old active prefix lengths 7200 and 6960,
renewed actual active length 47760 in both. Renewed exact-sequence
failed; receipt does not establish that the 240 renewed frames were
tail or stale. Native 44.1→48k trivial reference passed with 48000
active frames. PE32/64 rate-reopen both negotiated actual 44100 then
48000 with trivial method and reported logical completion; combined
active lengths 95630/95592 vs 96000, exact reference sequence failed.
These are all actual compatibility failures, not a conclusion that
the admission guard caused them. The sealed build remains unverified.

## Next native-only host-control A/B

[PulseAudio v16.1 protocol-native.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/pulsecore/protocol-native.c)
blob `672182fbc3eb41ae14e1cd03ed5919efbdfa0599`: drain handling
(1361–1412) may acknowledge when the memblock queue is not readable;
the underflow path (1472–1485) uses force or sink-input safe-to-remove
before acknowledging. A callback is explicitly not proof that every
sample reached the monitor recorder (or physical audio).
The actual leading-loss hash motivates separating sink/monitor
readiness from stream removal, rather than changing Wine.

Four native-only tests, no Wine archive/download/build or process,
same exact prior nonzero payload (hash-gated), private 48k stereo
S16LE, trivial resampler, actual norewinds=true sink argument,
same direct libpulse rate-variable stream attributes, route and
recorder PID, exact original active sequence. All trace missing
segment type, exact matching prefix/suffix and first/last indices
only where unambiguous, plus internal silent frames. No relaxed
oracle, recovery crop or raw PCM upload.

- Reference: normal direct drain and disconnect, positive.
- Force: the measured suspended sink + zero writable + immediate resume,
  direct drain and disconnect, reproduction.
- Force-hold: identical force/resume, after actual drain callback keep
  the same exact stream open until a new 96000 bytes of monitor capture
  are observed, verify route still exists, then disconnect. Not a
  product delay or arbitrary sleep.
- Force-prewarm: after actual forced writable exhaustion cork the real
  playback stream while still suspended, wait for its actual cork
  callback, resume sink while still corked, verify independent monitor
  recorder identity, actual non-suspended state and 96000 new bytes
  of all-zero pre-roll, then uncork via actual callback, finish and
  disconnect. This deliberately changes test host readiness before
  playback; both cork/resume paths may modify sink timing and a result
  cannot identify the exact internal PA event mechanism by itself.

All lanes require actual disconnect success, independent post-disconnect
progress, strict exact active PCM and no internal gap (there is no
intentional intermission once payload starts). Native positive failing
or directed prewarm/hold witness failing invalidates the corresponding
comparison. Historic candidate runtime red stays unchanged. If
prewarm arm resolves leading loss reproducibly while direct force
fails and hold arm does not, use that proven host control only in a
separate archive-only PE force replay of the same sealed candidate;
do not claim Wine fixed. If direct force fails to reproduce no causal
conclusion; if all force arms fail or readiness unproven, no PE force
promotion. Actual result pending.

## Actual native resume controls: 51984908251

[Run 51984908251](https://github.com/CaskPort/wine/actions/runs/51984908251)
artifact 17925234745 ZIP 4171 bytes SHA-256
`5b34043a522e975ec9fd0dd6567916837a20bf8ebacb678dd95be5f4ef157405`.
All four exact native controls ran; no Wine, candidate build or archive
was involved. Two strict passes and two red:

| Native lane | Exact actual result |
|---|---|
| Reference direct drain | 144000 / 144000, no gap |
| Force direct resume | 143280 / 144000, lost leading indices 0–719 |
| Force post-drain hold | same leading indices 0–719 missing even after 106560 bytes independent progress |
| Force cork/resume/prewarm/uncork | 144000 / 144000 exact, no gap, no extra frames |

Each force lane proved writable zero after native PA submission 6720
bytes with 569280 remaining. Prewarm verified actual corked stream,
sink/source resumed and 106560 new all-zero monitor bytes before
uncork, then complete input/drain/disconnect. Both red force controls
have the same exact suffix, not tail. This supports the specific
cork/resume/prewarm host-control sequence under measured native
conditions; the post-drain hold did not repair a leading loss. It
does not prove the precise internal PA timing mechanism or justify
changing Wine's Stop/Pause or global server configuration.

## Next focused sealed candidate PE forced observation

Use candidate artifact 17925757801 and previous build/runtime receipt
17925214079 from run 51976545055, verified metadata, exact outer/inner
SHA, source commit/tree, build/package steps success, previous runtime
failure and prior both-ABI successful actual playback receipts, same
installed Wine/wineserver/winepulse hashes before and after.
The previous PE force rows were not run. No new Wine build or source
change; compile diagnostic players only.

Six lanes: same-run native reference and native force-prewarm exact
positive prerequisites; PE32/64 original plain force and explicit
WinMM Pause/prewarm/Restart force. Plain force replay uses the same
exact original PE force probe and suspended 3s+0.5s observation;
it is retained as a separate diagnostic even though native direct
force has a known leading loss. A failed plain PCM row is red but
does not attribute native confounding to Wine.

For the new PE arm, after actual queue and suspended observation,
use actual waveOutPause; existing source WINMM_Pause invokes
IAudioClient_Stop → pulse_stop corks and clears started/PA timing
state (not drain). WINMM waveOutRestart sets stopped, calls
WOD_PushData and WINMM_BeginPlaying → pulse_start; it is not a
transport-only cork operation. Verify actual same Wine PA stream
index, PID-backed installed winepulse route, corked state and no
early WHDR_DONE, resume sink, independently re-witness resumed
zero monitor data (>=96000 bytes) while stream remains corked,
then Restart with unchanged logical paused position and still
pending header. Inspect actual uncorked route and strict completion,
ordered exact original PCM, missing segment classification, no
mid-payload gap. If already done before Pause, skip Pause and
record failure while running available actual PCM; no invented
success. The actual waveOutGetPosition is logical submitted frames,
not an admission/consumption measurement.

Even if successful, the PE Pause/prewarm arm changes WinMM state
and is **not equivalent to pure PA backpressure** or proof of
the candidate admission invariant in host runtime. A plain force
result cannot be isolated from the known native leading artifact;
source model remains the bounded direct admission proof. If native
prewarm prerequisite fails, the corresponding PE prewarm rows are
explicitly skipped (not successful); if native reference fails,
all PE rows are skipped. Actual close/tail/reset/rate red from
51976545055 remains independent and unresolved. No global drain,
resampler switch, fixed product sleep, heavy trace, or rebuild.

## Separate terminal-header discriminator (archive-only, not a repair)

This is orthogonal to the forced host suspension/Pause-prewarm replay.
Use the same exact sealed admission candidate and previous build/runtime
evidence; no Wine build, product changes, PA suspension, Pause/Restart
or verbose tracing. The existing original chirp
(144000 frames, stereo 48k S16LE, SHA-256
`8e7bdb4a6187e443f5967b8d3101081ee555d9c23b79c14bf2285b06de63ed6a`)
is retained. A separate 9600-frame file is literal stereo zero.
Both trailing controls submit the same total 153600 frames in the
same order and the same input SHA; the single audible header submits
144000. No leading prime or both-sided same-header guard repeat.

| Client | Header or payload arrangement |
|---|---|
| Native variable direct drain | original audible-only |
| Native variable direct drain | identical audible + trailing zero bytes |
| PE32 and PE64 | one audible header (terminal close baseline) |
| PE32 and PE64 | one header containing audible + trailing silence |
| PE32 and PE64 | physically distinct audible header then zero guard header |

Native direct-drain controls must pass on each matching total payload
before that group of PE rows can be interpreted. All use exact native
trivial/48k/no-rewind sink and independent monitor route, strict original
PCM oracle unchanged plus literal audible byte equality and zero outside
the aligned original audible interval. Report count, exact mismatch
location and route; never treat the guard silence as observed audible
frames or infer exact rendered zero duration from quiet capture.

The PE probes use the **same WOM_DONE callback-function implementation
on all three arms**, distinct prepared WAVEHDR objects and buffers for
the two-header arm, actual header flags and callback pointer identity,
atomic order/counters, and no extra callback I/O or playback sleep.
Both headers must be actually queued before any callback, with first
and second still pending; then exactly WOM_DONE order 1/2, both
WHDR_DONE and no WHDR_INQUEUE before unprepare and immediate close.
Single controls require exactly one WOM_DONE. Host observes actual
same installed WinePulse stream, bounded timing and exact total bytes.
No callback event coalescing is accepted as proof of two completions.

Source WOD_MarkDoneHeaders uses logical clock to select completed
headers, and WOD_PushData stops/resets when no first header remains.
App HOLD after one WOM_DONE need not prevent that auto-stop/reset.
With a separately queued second silent header, the first audible
header can complete while an independent later header is still
outstanding. If the native controls are exact and only trailing
controls preserve audible tail, that supports terminal-path
involvement under the measured conditions (not proof of a precise PA
consumption clock or product fix). If only the distinct-header arm
passes with the matched same-total single-header arm red, header-boundary
handling warrants further root-cause work. If single already passes,
the comparison does not reproduce the tail defect and no causal
claim follows. If both trailing controls remain red, no repair
recommendation follows solely from these observations. Original
historical red, forced replay result and source-model scope remain
independent. Actual result pending; source controls test exact input
identity, original/literal oracle positives and negative corruptions,
native prerequisites and unknown-cleanup stop.

### Actual forced and non-forced receipts; matched forced header follow-up

Hosted forced replay 51986019082, artifact 17927111524 (8110 bytes,
SHA-256 `7299dc767ea0623ec87caf68886abe578548b9d2b0e7df9b3f0104fdcd37e7fb`)
remained strict red. Both native controls were exact. Both original
EVENT PE Pause/prewarm lanes proved the same corked stream, zero
monitor advance (96960 bytes), stable logical 6000 samples, and
DONE144000, but captured the identical exact audible prefix143040:
960 tail frames lost, not a leading capture gap. Plain PE32 captured
a shorter contiguous source interval (240 leading/960 trailing);
plain PE64's exact missing interval remained unknown. The non-forced
header replay 51986650995 (receipt ZIP SHA-256
`eefa27adc9bb0c15e90468625161aaab21427bbea49943ea140f0e40a0d4f0fb`)
was 8/8 strict, including audible-only single-header both ABIs.
That non-forced result does not reproduce or solve the forced defect.

The next archive-only comparison deliberately uses the **same audible
signal as 51986019082**, SHA-256
`3b7f1224f2f4077f43293ae63fb332cb710437eea9bcdffe80223c1863e4a453`
(not the non-forced chirp), 144000 nonzero stereo frames, identical
prior suspended 3.5s/Pause/zero-monitor-prewarm/Restart protocol,
and the same private no-rewind/trivial sink. The two native controls
use actual zero writable/suspended sink, cork+resume+actual zero
monitor progression, uncork and explicit drain: audible-only and
audible + 9600 stereo-zero frames. Each matching native control
must pass before corresponding PE payload rows execute.

Both ABIs run the original **unmodified EVENT single header**
forced probe as a contemporaneous baseline plus three matched
FUNCTION callback variants: single audible, single audible+tail,
and two physically separate audible/silent headers. The last
two have identical total PCM bytes. All headers queue while the
sink is suspended, and no callback or completion is permitted
before Pause; actual pending flags and zero callback count are
checked at suspension, Pause and immediately before Restart.
Both callback arms share the same implementation, so function
versus event delivery is an explicit separate comparison, not
assumed timing-equivalent. The second WAVEHDR is pending before
Pause, which may change queue length/retirement: compare it against
the same total single padded header as well as the unpadded arm.
Receipt records unchanged paused logical position, matching PA
process/index/cork witness, no nonzero monitor prewarm data,
actual Restart, one or two correctly ordered WOM_DONE, final
logical position and successful close. The original force alignment
gate is unchanged: exactly all ordered nonzero audible samples,
no extras or internal silence. Zero guard duration itself cannot
be determined from quiet capture. No product sleep/drain, rebuild,
new waveform, speculative change or heavy trace is used.

If single still fails under the same callback mode while matched
guard variants pass, terminal-path timing merits a more precise
source investigation. If only the distinct-header variant passes,
compare outstanding-header boundary handling with the single
same-total variant. If both single controls pass, defect is not
reproduced, and if the EVENT control fails but FUNCTION single
passes, callback mode is a confounder. Native positive controls,
logical position and capture do not prove physical consumption
or the accepted-but-unconsumed invariant. Previous red receipts
remain unchanged. Actual runtime of this comparison is pending.

### Actual forced trailing controls and direct WASAPI boundary

Matched forced run 51988115330 (receipt ZIP SHA-256
`79bbd726ff7f67db852c1906dfe139641f710b3e543960bdf2ae3fc8e1dd2fe0`)
is strict 6/10, preserving both native controls and all four PE
trailing controls with literal ordered 144000 audible frames.
PE32 EVENT single lost exactly 960 terminal frames, FUNCTION single
720; PE64 EVENT single lost 720, FUNCTION single 480. Both same-header
and separate-header guard variants are exact in both ABIs. All PE
lanes used the same prior force waveform, same actual suspension and
zero-monitor prewarm, callback count and cleanup receipts. This
reproduces forced terminal loss across callback modes and shows
trailing runway, not the header boundary alone, removes the
**observable** defect. Silence padding is not a production repair.

Exact source control flow:

* `pulse.c` timer nominally retires admitted local bytes per period;
  `pulse_get_position` computes `clock_written-held_bytes`.
  Admission does not mean the server has played data.
* `waveform.c` WOD_MarkDoneHeaders removes queue entries based on
  IAudioClock; WOD_PushData emits WOM_DONE, and the next invocation
  with empty first header stops/resets. Immediate explicit close
  also stops. Pulse Stop corks without drain, Reset skips flush when
  nominal held==0, Release disconnects. A source model can therefore
  report completion while independently modelled accepted bytes
  remain pending, then destroy those bytes.
* `verify_terminal.py /path/to/exact/applied/source` extracts the
  actual candidate and predecessor source by exact hashes, including
  WOD empty branch, WINMM close Stop branch and actual Pulse
  disconnect block; strict C control tests reproduce the model
  failure in both auto Stop/Reset and explicit Close Stop, verify
  both consumed controls drop zero, and show an outstanding second
  header defers automatic Stop. All five controls passed locally.
  The model's host-consumed bytes are explicitly fake, not a hosted
  playback receipt. Existing source admission controls cover
  explicit Stop and Reset, invalid running/locked cases, haptic
  isolation and admission recovery; no production state change here.
* Do not add blanket asynchronous drain: libpulse v16.1
  `src/pulsecore/protocol-native.c` lines 1407–1413 can immediately ACK
  when the memblockq is unreadable; lines 1437–1443 suppress restart
  prebuffering when drain is pending; 1471–1489 contain actual
  underrun/safe-removal acknowledgment. `src/pulse/operation.h`
  44–48 documents cancel disables the client callback but does
  not stop server-side execution; `src/pulse/stream.h` 575–580
  allows only one drain per stream. Consequently an unconditional
  drain on explicit Pause/Stop or naive cancellation/reissue
  changes state semantics and does not prove physical output.

The next diagnostic is archive-only with same sealed candidate:
native reference and original force-prewarm must pass, then both
PE ABIs directly use shared IAudioClient event-driven rendering,
AC_BUFLEN=1s and the same WinMM Initialize flags, no WinMM callback.
They submit exactly the prior 144000-frame payload unchanged,
under actual suspended 3.5s / explicit Stop / same corked-stream
zero-monitor prewarm / Start. The fixture records actual buffer
size/frequency, pending data during suspension, unchanged paused
logical position, same active WinePulse driver PID/index and
strict exact ordered capture. The terminal criterion is actual
GetPosition=576000 (byte units, frequency=192000), all 144000
submitted and GetCurrentPadding=0.

Arm A calls Stop/Reset/release immediately upon that logical
criterion, **before** printing a receipt or waiting for host
commands. Arm B keeps the identical stream running, with no
further writes, until the independently routed actual monitor
contains the literal full audible sequence (at most 5s), then
calls identical Stop/Reset/release. Both verify position/padding
reset to zero. Independent monitor alignment and post-close
progress remain required in both, no extra or interior silence,
no extra/partial/missing frames accepted. The hold is a bounded
diagnostic intervention, not a user/product sleep or an assertion
about hardware consumption. If A loses terminal data and B is
exact, it isolates early retirement/terminal destruction at the
WASAPI/backend boundary without WinMM callback scheduling. If
both exact, the defect is not reproduced under this direct
route. If both red, a terminal wait alone is insufficient.
If direct route prerequisites fail, report unverified. Driver
timing/physical consumption, error handling and rate changes
remain distinct pending work. No broad repair, new build,
product change or weaker oracle; actual outcome pending.

### Direct WASAPI actual result and source-local timing witness (diagnostic only)

Direct replay 51990435510 authenticated receipt ZIP SHA-256
`11081c6816d7f66996979aebbf3d7b4021a1756c232f3945a70bf5cfeaef6379`:
native controls exact; PE32 immediate Stop/Reset loses exact last480,
PE64 last960, after actual all-submitted 144000/clock576000/pad0.
Both corresponding retained-running-stream arms exact full waveform;
PE64 monitor at the clock receipt had only143760 frames, followed by
actual full sequence while the same route was retained. This reproduces
false completion below WinMM, independent of WOM_DONE delivery.
It does not yet identify the correct PA timing predicate.

The existing nominal period timer already requests asynchronous timing
information, and pulse_write_index_catchup already obtains the cached
structure. The diagnostic-only `winepulse-terminal-witness` patch,
enabled only by `CASKPORT_TIMING_RECEIPT=1` on this separate branch,
copies those **existing** cached raw values with a fixed 64-entry
per-render-stream ring. No additional protocol query, timing
interpolation, drain, playback wait, write, queue change or cursor
retirement change. It also records the result of existing writes
(including separately counted synthetic silence), generation, request I/O sequence (detects any subsequent application or silence write), and
request generation/time, raw read/write indices, corruption flags,
sink/transport usec, playing, since_underrun, rate/frame size,
logical written/held/pending and clock, started/rebase/underrun flags.
Null/missing/corrupt/stale generation or negative index remains
unknown. The library cached stream index and local process PID are
matched against independent actual pactl route/driver map. No raw
PCM, prefix, private debug log or path is uploaded. Output is only
at release, after disconnect, and numeric bounded receipts are
validated for complete sequential ring, identity and final marker.

The public PulseAudio v16.1 def.h documents since_underrun in bytes,
and that playing alone does not prove device playback. The observed
raw queue estimate does not include buffered sink data; timing may
be stale and write-index corrections can include writes after the
request. Thus no consumption or production predicate is claimed
from the ring until actual data supports it. Start/Stop/Reset/rate
attempts advance the witness generation before existing operations,
so an in-flight previous-generation callback is not interpreted as
fresh; write failures and sentinel negative since_underrun remain
explicit. The local helper tests compile the exact extracted
diagnostic ring after reversible patch check, verify opt-in,
capture/haptic exclusion, wrapping, counters, generation, request I/O sequence (detects any subsequent application or silence write), and
request identity, stale/unknown/malformed parser controls.
This is source diagnostic instrumentation, **not a repair**.

One diagnostic-only hosted build uses exact prior patch tree plus
one witness patch, with no-trace and trace lanes on the same built
binary. Native reference/force-prewarm controls are unchanged.
PE32/PE64 direct immediate and monitor-held routes each run with
trace disabled, then enabled in fresh isolated prefixes and private
PA sinks. Runtime oracle remains strict, old red preserved, actual
no-trace and trace results reported independently. Source model and
actual runtime are separate. No release/merge.
