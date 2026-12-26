# Wine #68 MPEG-2/MP2 active seek: independent failure boundaries

Diagnostic only. No product patch, new Wine build, merge, or release.

## Authentic input

- Existing official #68 producer run 51620870350, PR merge
  `1740d11f327c11dff2903c248b013329de36362e`, patch tree
  `21edd64509f8e9e673a0c531032483a724ab5b00`, candidate artifact
  17783462206, inner digest
  `a73cc538c5cf1f63bca3def8f82671c3284782da2965af817d3b08f8f0f2760a`.
- Independent multi transaction discriminator run 51998111158, artifact
  17931901609, ZIP SHA256
  `c616ad9df3a9f6379cb1b063abe28cf68abd35bb15856349290d360b8d3aca3d`.
- Fixture from this artifact: exact 374496-byte TS, SHA256
  `189d2eb25b56355cb2d01db815054a03fee43c2e7df7cd1dd773fe00de3dd7dc`;
  fixture JSON SHA256
  `9f4d6e4161803cfe206fe53653e46d7f95c4c22a71381404a1d59ae56bd4ff24`.
  384 identified video frames and one MP2 audio stream.
- Test source is extracted from old post-apply Wine sources. The script
  strictly pins the exact PE reader callback, Unix AVIO/cache callbacks,
  and old read-free byte guard by SHA256. No Wine runtime or driver access
  on this native test. A fixture-only mock synchronous reader supplies
  actual bytes; the read-flushing branch and cache behavior are actual
  extracted source, and AVFormat/AVIO calls are actual FFmpeg.
- FFmpeg 6.1.1, libavformat 60.16.100, pinned source tar SHA256
  `8684f4b00f94b85461884c3719382f1261f0d9eb3d59640a1f4ac0873616f968`.
  The runner verifies the linked version, not merely a CLI version.

## Existing actual PE evidence, both ABI

| Plan | 1st requested target | Native targets | Per-pin current (audio/video) | 2nd requested target | Native targets | Per-pin current (audio/video) |
|---|---:|---|---|---:|---|---|
| graph -> graph | 1.64s | 0, 1.64(fail) | 1.64/1.64 | 3.24s | 1.64(fail), 3.24(fail) | 3.24/3.24 |
| audio -> video | 1.64s | 0 | 1.64/0 | 3.24s | 3.24(fail) | 1.64/3.24 |
| video -> audio | 1.64s | 1.64(fail) | 0/1.64 | 3.24s | 1.64(fail) | 3.24/1.64 |

All six real lanes fail. The seek caller's requested position is not the
native target when a different source pin is first. The other pin keeps
its old position, and its segment/timestamp is wrong or missing. Even
when the native target is correct, native demux seek can fail. A graph
request can return S_OK with both current positions updated despite a
native failure. Trace records show the seek thread entering AVIO offset
search, then the PE read callback returning zero below actual file EOF.
FFmpeg reports -1 (Operation not permitted). This is independent of
whether the graph dispatched the seek through both pins.

## Native discriminator

Run with an authenticated fixture and the exact post-apply checkout:

```sh
python3 -B scripts/tests/wine68-multi-native/run.py /path/to/post-apply-source \
    /path/to/pinned-ffmpeg-6.1.1-build /path/to/authenticated/seek.ts
# Alternatively "system" for FFmpeg development libraries, if version exact.
```

The preserved actual native log SHA256 is
`99c98907589eeca436e15c33098f15f28a99501400666036155b43117717126b`.
It records 80 exact native method trials for scans of 3, 100, 260, and
550 packets, target I40/I80, with/without read_flushing.

| Method | Unblocked (8 trials) | Blocked (8 trials) |
|---|---|---|
| existing generic avformat_seek_file, global presentation target | wrong P43/P83 | ret -1, non-EOF zero read |
| video stream avformat_seek_file, presentation target | wrong P43/P83 | ret -1, non-EOF zero read |
| video stream av_seek_frame, presentation target | wrong P43/P83 | ret -1, non-EOF zero read |
| exact fixture key DTS reference, not a product strategy | correct I40/I80 | ret -1, non-EOF zero read |
| exact fixture key byte reference, not a product strategy | correct I40/I80 | correct I40/I80, no callback reads in these cases |

All eight blocked generic probes receive exactly 18 non-EOF zero reads.
Actual PE read callback control at the same valid offset with read_flushing
set/clear proves this branch returned zero without performing SyncRead,
and the unflushed control reads exact bytes. Natural EOF control is
separate. Neither the timestamp nor byte oracle constants are proposed
as product offsets.

| Target | Key pts/dts | Key byte | First audio pts/dts at exact cut | First audio byte |
|---|---|---:|---|---:|
| I40 | 147600/144000 | 38916 | 143680/143680 | 39480 |
| I80 | 291600/288000 | 77832 | 287092/287092 | 78396 |

The existing conservative AVIO guard **permits 5/8** blocked reference
cuts in these four scan conditions, and **declines 3/8** (forward or
unproven reposition). Do not relax the guard based on no observed reads
in a particular fixture. The reference cuts deliberately run as
diagnostics even where the product guard declines, to separate an
observational result from an actual safe eligibility rule.

## Native multi index and PE transaction design boundary

Do not change the existing single-stream EOF/read-idle path or promote
this diagnostic as a repair. A separately named, initially first-pass
only multi index would need:

1. Exactly one supported MPEG2 video and one supported MP2 audio stream,
   original finite seekable byte reader, verified stream identities and
   positive time bases. Reject transformed input, unsupported streams,
   missing metadata, corrupt packets, overflow, unknown or changed input.
2. Independent per-stream contiguous timing/physical-position proof.
   MPEG2 video keys retain actual PTS, DTS and position; MP2 audio uses
   its own time base and proven sample-duration rounding, not the video
   DTS step. Audio in this fixture has 2351/2352-tick DTS increments
   from 1152 samples at 44100 Hz. Validate audio coverage around the
   selected video byte cut and first subsequent audio packet; preserve
   preroll and A/V offset rather than treating audio and video timestamps
   as interchangeable. General interleaving need not return globally
   monotonic file positions, so each stream must be tracked separately.
3. Choose the last actual video key PTS at or before the request, inside
   attested contiguous coverage, with sufficient audio coverage. No
   fixed frame-time subtraction. Require the existing AVIO read-free
   guard and exact final byte position. Decline before AVIO mutation
   when eligibility is insufficient. Validate both streams' actual
   post-seek packet delivery and frame/audio sequence separately.
4. Stop at first-pass scope. The actual first request observes 170
   video and 261 audio read completions; this is not a guarantee that
   every future target is covered or that the worker is idle. Existing
   one-shot index consumption is deliberate. Repeated/forward/backward
   seeks need a new generation-safe index strategy and source stability
   proof, not reuse of mutable source offsets. The official exact
   fixture's I80 is covered on the first pass, but this alone does not
   prove that its entry remains valid after another operation.

PE transaction prerequisites, before allowing any multi native branch:

- Admit and own a single seek transaction under streaming_cs; publish
  generation/flushing and prevent native reader retries. Verify worker
  completion and generation after downstream BeginFlush (and establish
  a bounded wait/notification protocol). Never hold streaming_cs across
  a general AVFormat call that can invoke a PE callback. A read-free
  indexed call can use the narrow existing lock guard only after
  revalidating no active native read, matching generation and active
  pin/stream identity.
- Generic timestamp seeking needs a distinct native ownership phase with
  reads allowed: quiesce worker, disarm only the seek owner's read
  cancellation, balance IAsyncReader flush independently of downstream
  delivery, and prevent Stop/Run/disconnect/another seek from changing
  source lifetime or flags until seek completes. Evidence that Wine's
  FileAsyncReader_SyncRead does not inspect its asynchronous flushing
  flag does not make arbitrary external IAsyncReader implementations safe.
- The parser currently invokes BeginFlush/EndFlush downstream and waits
  stream workers; strmbase Stop/Pause/Run hold filter_cs across cleanup,
  init and start. A lock held over downstream COM callbacks can reenter
  or deadlock with filter_cs, and Stop currently clears flags or waits a
  worker. Need an explicit lifecycle/transaction state machine with
  cancellation and ownership transfer, using only short state locks.
  Do not silently drop different overlapping requests, or assume a
  recursive critical section is a transaction. Explicit reentry behavior
  needs a contract and independent controls.
- For serialized absolute seek with no stop change, derive the native
  target from the actual caller's requested current (not sources[0]).
  Only after native success publish synchronized current positions for
  all active pins, while preserving each independent stop/rate and caller
  ReturnTime semantics; reset queues and issue new segments consistently.
  The graph fanout's next same absolute target should be a no-op only
  after successful publication. A failed native call must not mutate
  the caller's SourceSeekingImpl already, falsely clear queues, publish
  a successful segment, or mask its failure. Because native failure
  may mutate AVIO, complete recovery/rollback needs a separately safe
  policy, not only restoring the caller's memory fields.
- Merely replacing sources[0] with the caller changes no lock order,
  but turns a stale-zero native success into the observed correct-target
  seek failure and still leaves other pin current/segment stale. It is
  an insufficient separate product fix.
- Test independent direct/graph sequences, failed seek followed by retry,
  concurrent different requests, same-target graph fanout, Pause/Run/
  Stop/disconnect and callback reentry, both ABI and both active pins.
  Preserve old single-stream regression controls. No concurrency or
  lifecycle repair is claimed by the native diagnostic.
