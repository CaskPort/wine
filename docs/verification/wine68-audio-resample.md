# Diagnostic only: equal-rate WaveOut edge spill

Historical #65 run [48934101735](https://github.com/CaskPort/wine/actions/runs/48934101735)
is still red. Native unguarded playback had 360 leading quiet frames;
native guarded playback had zero bad frames. PE32/64 close, hold and prime
lost hundreds of edge frames. Both guarded PE runs had exactly seven
bad frames, four pre-reference active frames and one post-reference active
frame, relative RMS errors about 0.00013. Historical capture artifacts are
not available. The existing strict oracle rejects extra audio outside the
reference even when RMS is small; this remains unchanged.

The applied producer source has three independent relevant mechanisms.
WinMM uses shared IAudioClient with AUTOCONVERTPCM and the requested PCM
format. Winepulse maps PCM16 to S16LE at the requested sample rate and its
render connection explicitly requests PA_STREAM_VARIABLE_RATE.
Winepulse's timing catch-up and prebuffer logic can also write silence.
The historical report alone cannot determine which mechanism caused the
edge spill or the separate cold/close lost frames. PulseAudio v17.0
[resampler.c](https://github.com/pulseaudio/pulseaudio/blob/v17.0/src/pulsecore/resampler.c)
(blob ba18c92c45d5356f8c006413ba32003db2159f9f) confirms fixed equal-rate
streams force copy while variable-rate streams may use the auto-selected
Speex path or trivial fallback. Actual installed backend and pactl method
remain required evidence, not inferred from that source alone.

## Proposed no-build discriminator

Seal the exact existing public Wine producer run 51630307158, archive
17789856294, and both genuine PE startup evidence artifacts (producer
mouse matrix remains red). Same synthetic source, same 48000 Hz stereo
S16LE input, 200ms silence submitted on each end, same monitor capture
and old oracle. Four matched modes under each isolated daemon setting
auto and trivial: native fixed-rate libpulse, native variable-rate
libpulse, archived Wine PE32 WaveOut and archived Wine PE64 WaveOut.

Native pairs differ only by PA_STREAM_VARIABLE_RATE; both use the same
sample spec, channel map, input, explicit buffer attributes, prefill,
cork/uncork and drain. Native timing/buffer policy is not a complete
clone of Wine. Capture evidence records actual sink, monitor, recorder
and playback sample specification, channel map and exposed resample
method. Missing metadata is explicit, never inferred copy. A changed
rate, format or map prevents a same-format interpretation. Direct
pactl metadata plus mapped Winepulse ELF/own native PID proves the
actual active route. No user audio, microphone, physical output,
network capture, uploaded raw PCM, or product edits.

A repeated guarded native-variable edge error absent from native-fixed
would implicate the variable-stream/resampling path. Comparing the
guarded Wine rows between actual observed methods can further localize
the issue; if a different configured method is not actually negotiated,
the method comparison is inconclusive. Native fixed vs variable
comparisons cannot by themselves prove a Wine defect. A successful
guarded row does not resolve the historical cold or close/prime loss.
No oracle changes, no tolerance widening, no crop/per-block alignment.
Any row rejected by the original oracle remains NOT_VERIFIED and makes
the job fail. Cleanly quiesced PCM failures allow the remaining diagnostic
rows to run; ambiguous cleanup does not. Before invoking the first Wine
process, an exact private prefix marker is created. The SDL diagnostic
source-backed independent quiescence helper observes the prefix identity,
canonical server lock owner and exact installed process identity before
commands, then requires two independent unlocked/process-absent
observations after bounded server termination. Return codes alone never
prove termination. Unknown cleanup retains the entire private runner lane
and prevents all subsequent lanes; only fixed verdict receipts are uploaded,
never raw PCM, prefix, PID, or command logs. The helper is adapted only for
this lane path and private receipt. Deletion requires both lane and Wine
markers removed, exact canonical owned temporary lane, no symlink. An absence of metadata or route witness does not count
as PCM failure or success. The run is diagnostic, not merge-ready.

The copied original player/oracle are exact #65 blobs. The existing
producer verifier and raw startup oracle are byte-identical to the
previously verified SDL diagnostic except its one consumer ref literal.
Stepping through the seal checks preserves the historical mouse failure.
Local metadata 6/6 and full old stimulus oracle 3 positives and 13
rejections plus shifted tail, and seal controls 3 positives+16 negatives
passed. The lock/process and cleanup controls (7 tests, including real
POSIX lock ownership, real staged process discrimination, 12 negative
decision cases, unknown cleanup stops and retains, clean oracle rejection
continues) also passed; not Wine runtime evidence. Dot Cloud Pulse real socket creation is denied (EPERM); no
native playback, PE compile or Wine runtime verification claimed here.
Hosted libpulse-dev and MinGW compile gate required.

## Actual diagnostic run 51964609942: recorder telemetry blocked playback

[Run 51964609942](https://github.com/CaskPort/wine/actions/runs/51964609942)
failed before playback in all eight lanes. Exact evidence artifact 17918104742,
ZIP SHA-256 `adb461e859761b862a1cb81a2d63a6c18b48ef9ccb67f29a9bf7ed4d429ddcae`
(6352 bytes). The actual runner reported PulseAudio 16.1, pactl 16.1,
libpulse compiled/linked 16.1.0. Every lane reported exact 48000 Hz S16LE
stereo front-left/front-right sink and monitor, same 144000-frame signal
and 163200-frame guarded input. Every lane reached the recorder metadata
parser then returned `unexpected resample method`, before its recorder
method receipt or playback witness. Four PE prefix cleanup receipts were
QUIESCED. No PCM verdict or resampler cause can be inferred. The previous
metadata parser accepted missing/null but incorrectly rejected an empty
string. The earlier receipt itself did not record the rejected field, so
its exact prior value is not established.

PulseAudio v16.1 public source explains the empty-string case:
- [source-output.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/pulsecore/source-output.c#L451)
  (blob `2e2b7a274a52cb0eaaec3cb0c05b6e7925e4518c`): an absent resampler
  leaves the actual method PA_RESAMPLER_INVALID.
- [protocol-native.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/pulsecore/protocol-native.c#L3471)
  (blob `672182fbc3eb41ae14e1cd03ed5919efbdfa0599`) passes the actual
  method through pa_resample_method_to_string.
- [resampler.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/pulsecore/resampler.c#L811)
  (blob `b035f67edc009f6211cc15b3c8bfe77279951595`) returns NULL for an
  invalid method, and lines 773–809 enumerate the recognized method names.
- [pactl.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/utils/pactl.c#L1481)
  (blob `2761ebaaff366bd7a45a056fc9f9cc0e2b9de374`) passes that string
  to the JSON encoder.
- [json.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/pulsecore/json.c#L900)
  (blob `e2010e9fca5da96240883dc621fa45ee3ad7c338`) explicitly converts
  a NULL C string into the empty JSON string.

The correction records missing, null and empty as distinct provenance
fields but always as **unreported**, never the literal method "copy".
A named v16.1 enumerated method is recorded verbatim; any other value fails
closed with its bounded type and token-prefix fingerprint (no raw arbitrary
string). An unreported method permits the same strict PCM diagnostic
because sink/monitor/recorder format and route remain unchanged, but it
cannot establish actual resampling or copy behavior or identify the
cause. The original strict waveform oracle and cleanup/retention rules
remain byte-identical, with no crop, tolerance widening, replacement
data, or weaker route witness. Retry modifies only the workflow parent
scope/pin, metadata parser and these notes; same sealed candidate and
same eight lanes, no Wine build.

## Actual guarded discriminator: run 51965482759

[Run 51965482759](https://github.com/CaskPort/wine/actions/runs/51965482759)
was red under the unchanged strict oracle. Exact artifact 17918723220,
ZIP 9472 bytes SHA-256
`eca1174b8c6de987646f79129bd91362dd74978fc4c3408d8b8f6d183a21a1ba`.
All eight actual lanes ran, each using 48000 Hz stereo S16LE throughout
the observed sink, monitor, recorder and playback path; four PE prefix
quiescence receipts are QUIESCED. Native fixed auto and trivial both
reported the method unreported (empty) and had zero bad frames, zero
spill and zero RMS error. Native variable auto, PE32 guard auto and
PE64 guard auto all reported **speex-float-1**, the same seven bad edge
frames, four pre-reference and one post-reference active frames, relative
RMS 0.000126/0.000135 and worst 5 ms block 0.001236. All three failed
because of extra audio outside the reference. Native variable trivial,
PE32 guard trivial and PE64 guard trivial all reported actual **trivial**
and zero bad frames, zero spill and zero RMS error. Five of eight passed;
the three original strict failures remain red. The native variable-rate
control reproduces the guarded error with no Wine binary, and isolated
method change removes the same defect for native and both Wine ABIs.
This establishes the guarded edge witness as a host PulseAudio
variable-rate Speex effect, not a Wine-specific defect. No production
resampler setting is changed; forcing a low-quality method globally
would risk a different actual rate-conversion regression.

## Separate cold/close/prime loss: next no-build discriminator

The hundreds-of-frames losses from historical #65 cold/close/hold/prime
were not resolved by the guarded run. New run uses **only** the original
unguarded close and hold input, or 200 ms leading silence for prime
(no trailing guard in any new row). The old exact stimulus waveform,
PE player, PCM oracle, sealed Wine archive, startup provenance and
source-backed independent prefix cleanup are unchanged.

Twenty-four actual rows, twelve per isolated daemon method setting
(trivial first, then auto):

| Path | Modes |
|---|---|
| Original #65 native pacat CLI (same raw format/latency/file) | close, prime |
| Independent native libpulse, fixed-rate | close, prime |
| Independent native libpulse, variable-rate | close, prime |
| Original PE32 WaveOut | close, hold, prime |
| Original PE64 WaveOut | close, hold, prime |

The native pacat route retains the exact old CLI and records successful
process exit, not a direct observation of its internal drain callback.
The paired native libpulse controls use identical sample format, buffer
attributes, prefill/uncork/chunk policy and explicit successful drain
callback, differing only in variable-rate flag. Their new receipt
records frames submitted, prefill frames, uncork, final write and drain
elapsed milliseconds, without requesting new stream timing APIs.
The explicit native drain means a separate native hold is redundant
for this discriminator; Wine hold is retained because the unchanged
PE fixture uses WOM_DONE/WHDR_DONE as its completion indication before
sleeping 500 ms then unpreparing/closing. No additional Wine API call or
debug traces are inserted before close. The PE receipt retains the
original GetTickCount64 duration and successful close indication.

Capture receipt records monitor bytes before player launch, at first
identified playback route, at player exit, and after the existing
post-roll, plus monotonic elapsed milliseconds. These observed buffer
counts and clocks are asynchronous observations, not exact playback
positions. PulseAudio v16.1
[pactl.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/utils/pactl.c#L1356)
(blob 2761ebaaff366bd7a45a056fc9f9cc0e2b9de374) exports buffer, sink and
source latency microseconds; the receipt includes the actual bounded
numeric values or "unreported", never an invented zero. No new polling
or logging inside the real-time playback loop.

Interpretation is deliberately split: matching leading losses on native
cold but not primed rows would implicate common monitor/client startup
scheduling. Losses exclusive to the PE rows in **actual trivial**
same-format lanes, with native explicit-drain rows complete, would narrow
a Wine-specific playback timing/close issue independent of the guarded
Speex edge effect. A PE trailing loss reduced by hold would further
localize completion/teardown timing; prime removes startup loss only
if the actual witness does so. If native controls also lose frames,
that is not evidence of a Wine-specific defect. Actual negotiated
method and rate/map determine whether a method comparison is usable.
No tolerance change, no crop, no synthetic completion insertion, no
guarded repeats, and no product patch/release. Any strict failure
still makes the diagnostic red. Cleanly quiesced failures continue;
unknown cleanup retains the lane and stops. Only bounded text evidence
is uploaded, never PCM, raw command output, prefix or PID.

Local fixture inventory/payload and native-drain receipt parser controls
plus prior cleanup suite passed, as did the unchanged PCM oracle, seal
controls and extended bounded latency metadata controls. New native C
requires actual hosted libpulse-dev compilation/run; local Dot sandbox
has no headers and denies native Pulse sockets. No actual cold/hold/prime
result is claimed yet.

## Actual 24-lane cold/prime discriminator: run 51966914608

[Run 51966914608](https://github.com/CaskPort/wine/actions/runs/51966914608)
remains red, seven strict passes of 24. Evidence artifact 17919262880,
ZIP 26043 bytes SHA-256
`6ec8a917664d8b0ceb1a09f38d56665d394ccc928c8a9cccc4d51673ce7c243c`.
The measured rows used the same 48000 Hz stereo S16LE format and actual
fixed/native variable/Wine route. The following table is from the actual
receipts (bad frames; leading quiet/trailing quiet frames; active pre/post
spill frames). A nonzero value may still differ in amplitude; the
original oracle determines strict pass/fail.

| Path/mode | Trivial configured, bad; lead/tail; pre/post | Auto configured, bad; lead/tail; pre/post |
|---|---:|---:|
| Native pacat close | 360; 360/0; 0/0 | 360; 360/0; 0/0 |
| Native pacat prime | 0; 0/0; 0/0 | 0; 0/0; 0/0 |
| Native fixed close | 720; 720/0; 0/0 | 720; 720/0; 0/0 |
| Native fixed prime | 0; 0/0; 0/0 | 0; 0/0; 0/0 |
| Native variable close | 720; 720/0; 0/0 | 728; 720/8; 0/0 |
| Native variable prime | 0; 0/0; 0/0 | 12; 0/8; 4/0 |
| PE32 close | 240; 240/0; 0/0 | 83; 75/8; 0/0 |
| PE32 hold | 240; 240/0; 0/0 | 100; 92/8; 0/9 |
| PE32 prime | 0; 0/0; 0/0 | 12; 0/8; 4/9 |
| PE64 close | 240; 240/0; 0/0 | 70; 62/8; 0/0 |
| PE64 hold | 231; 231/0; 0/0 | 248; 240/8; 0/0 |
| PE64 prime | 0; 0/0; 0/0 | 54; 0/50; 4/0 |

Native fixed and pacat both reported unreported method;
native variable and Wine actual auto method was speex-float-1 and actual
trivial method was trivial. All five trivial prime paths passed; all
cold/hold trivial failures were leading-only, with zero tail loss and
zero spill, including both Wine ABIs. This means the measured
historical cold leading loss is reproducible on native clients, and
there was **no measured Wine-specific residual tail in the trivial
test environment once the guarded resampling confounder was removed**.
This does not establish correctness on every backend. PE32 auto hold
and prime have nine post-active frames (peak 10942); PE64 auto prime
has 50 trailing quiet frames instead of native variable's eight. The
auto unguarded tail/spill differences are not resolved by the guarded
result and cannot be claimed fixed. Historical #65 remains red. No
justified product patch yet.

## Optional native-only null-sink rewind discriminator

The next narrow A/B does not use or download Wine. PulseAudio 16.1
[module-null-sink.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/modules/module-null-sink.c)
(blob `714a81a6397324e30cf98a573c1876a0453620d4`) documents the
`norewinds` switch (line 57), selects zero maximum rewind with that
switch (125–128, 407–419), and implements rewind/render timing
(195–253). [sink.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/pulsecore/sink.c#L1097)
(blob `0f0dc56fc2c3b3e039bd7a0be0ffc4a9a9ec34f5`) passes a sink
rewind into its monitor source. [source-output.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/pulsecore/source-output.c#L864)
(blob `2e2b7a274a52cb0eaaec3cb0c05b6e7925e4518c`) handles the
monitor output delay queue and rewind. That is a specific source-backed
test of this virtual sink's rewind behavior, not an arbitrary latency
parameter search or proposal to change production audio.

Five isolated native-only lanes, always trivial configured and fixed-rate
playback: exact prior pacat cold default vs norewinds=true; exact prior
native fixed direct-drain cold default vs norewinds=true; native fixed
prime norewinds=true positive control. Each verifies the one actual
module-null-sink's argument from pactl, same original virtual sink/monitor,
same original waveform bytes, same log level and pre-roll/capture/post-roll,
exact native PID/route, all actual same PCM format, original strict
oracle, and prior bounded latency/timing receipt. An unreported method
remains unreported, not inferred copy. Only exact private child handles
are terminated; ambiguous cleanup retains the private lane and stops.
No Wine process, archive download, PE build, production configuration,
physical audio, microphone or raw PCM upload.

If disabled-rewind cold is intact while same-run default reproduces
cold loss and the no-rewind prime control remains intact, the cold
artifact depends on this virtual null sink's rewind setting under these
test conditions; it does not prove the precise event sequence or justify
disabling rewinds globally. If the matched default fails to reproduce,
or no-rewind positive fails, no causal conclusion follows. If both
cold lanes remain red, the switch alone does not explain cold loss.
No additional guarded or 24-lane replay. PipeWire/Pulse bridge may be
useful on the target system later; its isolated hosted routing has not
been verified, and no substitute is represented here as a PipeWire
runtime result. Local socket restrictions still prevent actual Pulse
execution. Only native probe compilation and actual hosted five-lane
results remain pending.

## Actual native rewind A/B: run 51968267747

[Run 51968267747](https://github.com/CaskPort/wine/actions/runs/51968267747)
is red because its strict oracle deliberately retains the failing default
controls. ZIP artifact 17919528502 SHA-256
`121389986fa9dd08d707034c3423c90a4cbd1efbb4fb15a3dd49ca4ebc8d756e`.
All five native lanes witnessed the exact requested sink module argument,
route, S16LE 48000 Hz stereo and original waveform/payload. Three
no-rewind lanes were exact, both default cold lanes lost leading samples:

| Client and input | Actual module setting | Bad frames | Leading/trailing quiet | Active pre/post |
|---|---|---:|---:|---:|
| pacat cold | default | 360 | 360/0 | 0/0 |
| pacat cold | norewinds=true | 0 | 0/0 | 0/0 |
| fixed-rate libpulse cold | default | 720 | 720/0 | 0/0 |
| fixed-rate libpulse cold | norewinds=true | 0 | 0/0 | 0/0 |
| fixed-rate libpulse prime | norewinds=true | 0 | 0/0 | 0/0 |

The cold-loss artifact therefore depends on the virtual null sink's
rewind setting under these measured native conditions. This does not
prove a specific rewind event sequence; no event trace was taken. It
does not justify disabling rewinds in Wine or in a user's audio server.
Fixed/recorder resampler fields were unreported, not inferred copy.
No Wine process was involved and the historic #65 result is unchanged.

## Follow-up: sealed Wine and native variable-rate no-rewind comparison

Reuse the exact producer archive and independently verified PE32/PE64
startup witnesses from run 51966914608. Compile only the existing native
and PE diagnostic probes, not Wine. Keep the original oracle, waveform,
playback callback and all seal/quiescence fixtures unchanged. All lanes
now require the actual single null sink to report `norewinds=true`;
the known fixed-rate cold native/trivial positive control plus native
variable-rate close/prime and both Wine ABIs close/hold/prime, under
trivial and auto (17 rows). Each uses a fresh sink, monitor, private
Pulse socket, exact route and same original input; actual same rate and
format are required. A variable playback route must report the same
named resampler actually measured previously (trivial or speex-float-1);
a different or unknown method cannot establish an equivalent comparison.
An unreported fixed/recording method is retained as unreported, not copy.

The native fixed positive should remain exact. The native variable-rate
trivial/auto rows isolate the host resampler after removing the
rewind-dependent cold artifact. If both Wine trivial ABIs have no
leading or trailing loss but auto differs in tail/spill, compare actual
native variable auto direct-drain receipts. If Wine trivial still loses
samples while native trivial is exact, this is a genuine residual in
the measured Wine path requiring targeted investigation; it is not by
itself proof of a particular WinMM/Pulse drain bug. If native control
fails or a setup/route/cleanup/recognition check fails, the associated
comparison is inconclusive. A repeat of historic strict auto failure
remains red; no changed tolerance, recovery crop, product configuration,
or global resampler setting. No raw PCM or Wine prefixes are uploaded;
unknown cleanup stops all subsequent rows and retains only private
runner-local files. Actual 17-lane result pending; local synthetic
inventory/metadata/cleanup controls plus the existing fixture and seal
tests passed. No physical audio or PipeWire runtime claim.

## Actual 17-lane no-rewind result: artifact 17919979902

The exact evidence ZIP artifact 17919979902 is 20951 bytes, SHA-256
`61a0e736a0fdba20cb75888a0be0a6c07fcff8ba65db788d692f54ba48b8fe5a`.
All 17 lanes witnessed `norewinds=true`, same negotiated format and
expected actual method, and all PE prefixes were independently quiesced.
Strict five passes of 17. Native fixed trivial cold and native variable
trivial close/prime, plus both Wine trivial HOLD lanes, were exact.
The four Wine trivial CLOSE/PRIME lanes failed at the tail only despite
WHDR_DONE and successful waveOutClose, with no leading or spill samples.
The strict oracle is unchanged.

| Route | Close (bad/quiet-tail) | Hold | Prime |
|---|---:|---:|---:|
| Native variable trivial | 0/0 | — | 0/0 |
| Native variable auto, actual Speex | 12/8 | — | 12/8 |
| PE32 trivial | 480/480 | 0/0 | 480/480 |
| PE64 trivial | 720/720 | 0/0 | 720/720 |
| PE32 auto | 560/556 | 68/64 | 496/492 |
| PE64 auto | 550/546 | 298/294 | 499/495 |

Native variable auto and Wine auto have additional edge error and
primed auto pre-active spill. The trivial comparison removes both
known confounders (native rewind cold loss and Speex edge response)
and exposes a genuine residual Wine terminal path failure under the
measured conditions: 10 ms (480 frames) PE32 and 15 ms (720 frames)
PE64. Existing HOLD is only a discriminator; adding a fixed sleep to
product code would not be a valid repair. No actual PA terminal drain
was observed by WHDR_DONE, and a successful waveOutClose is not proof
that PA rendered the last bytes. Do not modify the resampler or disable
rewinds globally.

### Source comparison and terminal hypothesis

The exact applied source hashes are:
`dlls/winmm/waveform.c` SHA-256
`6e33bb09d4d224c74dd950f8a5b5c4e56d9dc550b327f554292223ac6d6223d9`;
`dlls/mmdevapi/client.c`
`6947e694f86591da53e47408712fe7f37158e858188e48fab5f767923e969cea`;
`dlls/winepulse.drv/pulse.c`
`8f472b3356118fd97d661b91fffb9a0e8755c10f4fa8640f800e81ee7b219f95`.
WOD_MarkDoneHeaders (1436–1484) uses IAudioClock position to choose
completed headers, then WOD_PushData sets WHDR_DONE and calls WOM_DONE
(1620–1629). WOD_Close can stop the WinMM device immediately
(1270–1296), while the normal empty-queue push stops/resets it on the
next event (1503–1510). The mmdevapi client_Stop passes through to
pulse_stop, which corks playback (3618–3622); pulse_release_stream
disconnects, no explicit drain (3481–3501). Meanwhile the render timer
decrements held_bytes one period "regardless of what PA does"
(3383–3386), and pulse_get_position reports clock_written-held_bytes
(4207). These operations can report logical completion before real host
consumption, which is compatible with the observed close/hold contrast.

The [upstream Wine 12.0-rc1 pulse.c](https://github.com/wine-mirror/wine/blob/wine-12.0-rc1/dlls/winepulse.drv/pulse.c)
blob `0539a4601bef5ded54727d57b90eb4b20b9187f1` already used nominal
period advance after start, but also read actual Pulse time
(1590–1605) and explicitly let playback absorb a period of initial
latency (1619–1628). The current
`patches/valve-audio/0003-winepulse-process-timer-updates-from-pa-main-loop.patch`
(SHA-256 `4258594b3118e07731bc731bdf44ee94fd111d63bdf541e0eec7a0a367954db8`)
removed this startup absorber in favor of the PA event-loop timer.
[Upstream waveform.c](https://github.com/wine-mirror/wine/blob/wine-12.0-rc1/dlls/winmm/waveform.c)
blob `5b9134da69626650ad74a4b2f3e2b8df8e881b55` also completes headers by
clock position (1413–1432), then WOM_DONE (1603). The source delta
supports the terminal timing hypothesis but neither proves the sole
cause nor authorizes blindly restoring a startup sleep or changing
all PA stream stop semantics. A normal explicit pause/reset/discard
must not be turned into a blocking drain.

### Next archive-only terminal observation

Five isolated trivial/no-rewind trace lanes: native variable close
(explicit drain positive), PE32/64 close versus existing hold. Use the
exact previously sealed Wine archive and original PE/native playback
and PCM oracle. A native diagnostic-only shared object observes actual
libpulse calls to write, cork, flush, drain and disconnect and caches
read/write index, playback/sink latency and time from
`pa_stream_get_timing_info`. No extra timing requests or changes to
calls, callback, buffering, sleeps or audio content; the interposer is
only loaded for the player, not the daemon/recorder or registry setup.
The recorded app PID and actual pactl sink-input index must match,
and the live process must map the exact interposer and (Wine lanes)
sealed winepulse.so. Raw logs remain inside private lane storage.
Only bounded summaries are emitted, including final successful write
and terminal operation ordering, and actual Wine debug terminal clock,
client_Stop/Reset/WOD_Close order. A stale (>5 ms), invalid, negative
or inverted cached index is reported unknown, never zero. A recent
snapshot is still not an extrapolated current index; even zero client
queue does not prove sink drained. No PID, raw debug log, raw PCM,
addresses or prefixes uploaded. Forwarded operation results are
recorded without inventing callback success; native explicit drainage
still uses the original observed completion callback.

The trace itself can perturb timing, so same-run native/HOLD positive
and CLOSE red reproduction are required before interpreting it.
An unproven trace is reported independently without suppressing the
original PCM oracle. Exact recent pending bytes at premature terminal
cork/disconnect plus a fully advanced Wine logical clock would support
a targeted clock/terminal correction; unknown timing remains unknown.
Explicit paused/reset behavior, short buffers, queued/continuous
buffers, two ABIs and genuine end-to-end playback would require
separate regression tests before a product change. No product patch
or new Wine build in this step.

### Terminal trace compile failure and retry guard

[Run 51970832916](https://github.com/CaskPort/wine/actions/runs/51970832916),
job 160685122625, failed compiling the diagnostic interposer with fortified
headers: terminal_trace.c:67:11 ignoring the return value of write
(`-Werror=unused-result`). No playback/runtime verdict was produced.
The retry preserves all five exact lanes, original oracle, archive and
route witnesses. Explicitly check the append return and close status.
Any short append, write/open/close error or overflow invalidates a
pre-created private health witness (unlink, with truncation fallback)
and sets a sticky process flag; subsequent receipts stop rather than
reporting a normal completion. The parser requires the exact health
witness and a complete final newline in addition to all existing
route/terminal checks. A failed trace cannot suppress the PCM oracle
and the original PA call result is untouched. Health and raw trace
remain confined to private lane storage; neither is uploaded.

Local strict compile used official PulseAudio v16.1 headers and
`-O2 -D_FORTIFY_SOURCE=2 -Wall -Wextra -Werror` linked to installed
libpulse.so.0. Real no-server disconnect with diagnostic interposer
and injected short-write and EIO cases all preserved the actual
libpulse return code -15. Normal append produced 58 bytes and retained
health; forced short append produced 29 bytes and invalidated health;
forced EIO produced zero bytes and invalidated health. This proves
the error-handling path, not actual sound playback. The independent
parser accepts an exact health marker and rejects missing, empty,
symlinked and truncated witnesses. Actual hosted five-lane result
remains pending on retry.

Terminal trace v3 (actual run 51971416384): compile and playback succeeded through recording, but all five lanes then raised ImportError. A shared library named terminal_trace.so shadows terminal_trace.py under Python module discovery. A real compiled dummy DSO reproduces the import failure; rename only the diagnostic DSO to libterminal_trace.so and run the parser import and controls after compiling it. The actual PCM oracle remains unchanged, and these prior five lanes are unverified.

### Actual terminal trace and partial-receipt correction

[Run 51972265856](https://github.com/CaskPort/wine/actions/runs/51972265856)
executed all five strict PCM rows after the diagnostic DSO basename
was separated from the Python parser. Artifact 17920589992 ZIP
SHA-256 `a70d24e54354558dfc88132b1bec34f2f80d4b390a9d4f35dedb50cca02bfdf9`.
Native variable close was exact, with 201 matched PA calls, 198
successful positive writes totaling 576000 bytes, explicit drain
queued 54 us after final write, observed callback success and
disconnect 30138 us after final write. Native cached timing was
unreported/invalid throughout. PE32 and PE64 close each lost exactly
240 frames at the tail, both HOLD lanes were exact; all four PE
prefixes quiesced. However the prior terminal parser returned
"route disconnect missing/ambiguous" for all PE lanes, discarding
observed calls and independent Wine debug. Full terminal trace is
therefore unproven and overall only native was green; no inference
from missing terminal observations.

A source-level diagnostic correction: actual Wine pulse_release_stream
calls pa_stream_disconnect only if PA_STREAM_IS_GOOD, then waits and
pa_stream_unref. A non-ready stream cannot return a valid sink-input
index. The [PulseAudio v16.1 stream.c](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/pulse/stream.c)
blob `0aa6273969a876f8a076203de83473c6b8486612` confirms that
pa_stream_get_index requires READY, and pa_stream_get_timing_info can
set PA_ERR_NODATA when no timing is valid. Native direct-drain control
does not request timing at all. Therefore this retry observes actual
Wine calls to update_timing_info/get_timing_info/get_time, forwarding
their arguments, results and callback unchanged, and does not call
the timing getter a second time from the observer. No additional PA
requests or timing callbacks are created. It also observes unref
before the reference may be freed, without interpreting it as final
release. A private pointer token links rows with a uniquely identified
live PID/index, but is never uploaded; a subsequent non-ready row
on that object is explicitly an associated unknown index, not exact
route proof. Conflicting object/index matches fail closed. Numerical
counts and terminal operation ordering survive a missing disconnect.
Exact disconnect remains required for full proof; missing/ambiguous
or associated-only disconnect does not become success.

The last observed getter can be compared with final successful write
and terminal call timestamps; a getter predating final write cannot
describe the terminal queue. A stale/invalid/negative/inverted
snapshot remains unknown, never inferred as zero or actual current
sink position. The separate Wine debug summary is retained even if PA
trace is missing and vice versa. Actual timing-getter and unref counts,
exact vs associated-unknown route identity and operation results are
bounded numerical summaries. Same five lanes, strict PCM oracle,
sealed archive, private cleanup and health witness unchanged. Local
strict fortified compile and no-server forwarding/error controls pass;
new independent identity/partial trace and stale-cache tests pass.
No actual hosted retry result yet and still no product drain change.
