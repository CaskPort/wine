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
