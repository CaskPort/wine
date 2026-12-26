# WinePulse logical clock unit consistency

## Reproduction and scope

On exact #68 applied source, `pulse_get_position()` calculates its logical
byte position from `clock_written - held_bytes`. Shared IAudioClock reports
bytes and GetFrequency reports sample rate times block align. The same
function handles IAudioClock2 with the `device` argument, returning frames.
However the current code converts to frames **before** applying and updating
its one monotonic floor `clock_lastpos`.

The public interface wrappers in `dlls/mmdevapi/client.c` pass `device=FALSE`
for stream GetPosition and `device=TRUE` for device GetDevicePosition, using
the same stream handle. A shared 48 kHz stereo S16 stream at logical 144000
frames returns 576000 bytes for GetPosition; then the old code clamps device
position 144000 frames up to 576000 frames, a 4x wrong result. Querying device
first, stream second, and device again reproduces the same contamination.

Microsoft specifies [IAudioClock::GetPosition](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclock-getposition)
units interpreted via GetFrequency, and
[IAudioClock2::GetDevicePosition](https://learn.microsoft.com/en-us/windows/win32/api/audioclient/nf-audioclient-iaudioclock2-getdeviceposition)
returns frames. This patch corrects the existing driver's internal unit
conversion; it does **not** implement a hardware-origin reference clock.

Use a byte-domain monotonic floor, and convert only the returned value.
No new time prediction, PA drain, padding, sleep, rate adjustment, haptic
behavior, stream buffer accounting, or capture policy. Existing reset and
rate transition clear both logical clock fields. No new state or dependencies
on the separate write-acceptance fix in #86. The clean #68 and #86 source
functions and lifecycle are byte-identical before this change.

The actual terminal audio-loss fixtures use IAudioClock, not IAudioClock2.
This unit bug cannot explain their missing PCM tail and does not close that
issue. The physical clock remains distinct from the logical byte counter.

## Boundary conditions

- On a valid nonnegative logical byte counter, clamping first and converting
  once retains both monotonicity and integer-floor behavior. There is no new
  multiplication and no overflow up to representable signed 64-bit byte
  positions. Frame sizes 1, 2, 3, 4, 6, 8, 12, 16, 24, 32, 64 covered.
- Pulse's `pa_frame_size` requires a valid sample spec and returns sample size
  times positive channel count. Successful stream setup already calls it to
  establish a nonzero period; invalid stream exits before any conversion.
  A zero-frame initialized stream is not an admissible backend event.
  The test gives an invalid stream a zero-frame fixture and confirms early
  error, no divide. The patch does not add an unrelated invalid-format API.
- Existing exclusive-mode creation is rejected by this driver; its remaining
  defensive clock branch uses frame units consistently and is modeled, not
  claimed as actual exclusive playback support. Valid ALSA-haptic path with
  no PA stream still uses the same logical byte counter; no physical DualSense
  test implied. Rate changes retain frame size and clear prior clock state.
- Existing source also has a separate capture arithmetic issue when pending
  capture bytes exceed released bytes (`clock_written - held_bytes` underflows).
  This patch intentionally leaves that arithmetic unchanged, including the
  reproduced invalid huge capture position. Do not claim capture-clock repair;
  capture and physical device semantics need independent reference tests.

## Verification

Exact #68 product head `a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b` tree
`fb87cbc7f0ff8e50307f08c0f3b945d407866797`, original patches tree
`21edd64509f8e9e673a0c531032483a724ab5b00`. Source preimage SHA256
`8f472b3356118fd97d661b91fffb9a0e8755c10f4fa8640f800e81ee7b219f95`,
postimage `2620e1082eda22190d0adba88c8422269fc832c1a9ad2c8fa8e2ab09c4df4842`.

After cumulative apply:

```
python3 -B scripts/tests/winepulse-clock-units/verify.py .
```

This verifier reverses only the unit patch in an isolated source copy,
compiles old and new actual source functions, validates exact public wrapper
source and unchanged Start/Stop/Reset/rate/padding paths. Old source deliberately
fails the same candidate interleaving test, new source passes 22 frame-width/
mode controls plus near-INT64_MAX, haptic, invalidation and explicit capture
underflow boundary. Reset/rate assignments are injected model state, not actual
Wine calls. No full Wine build or actual PE execution is claimed from the source
controls. A separate PE32/64 test should query both public interfaces while
stopped at a nonzero position (same-archive known-good audio monitor receipt),
then Reset and verify unit-zero results. Actual IAudioClock2 hardware origin,
physical haptics and capture correctness remain unverified.
