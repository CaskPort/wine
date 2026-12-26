# MPEG-2 TS partial first-pass seek (read-idle only)

## Reproduction

Exact current #68 head `a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b` and
[archive replay 51992967493](https://github.com/CaskPort/wine/actions/runs/51992967493)
showed a wrong compressed packet on the active, single-video-stream TS seek
for both PE32 and PE64. The verified 384-frame fixture SHA-256 is
`42ba7758ad99be58a3ce6d6f10d0fa7a50b28f2946c952a514cdbef24cb43fc0`.

At target 1.64 seconds, the first-pass index was valid but incomplete.
The selected packet was P43 (PTS 158400, DTS 147600, position 16920,
size 146), rather than I40 (PTS 147600, DTS 144000, position 16356,
size 455). FFmpeg's timestamp seek is not a presentation-keyframe lookup
for this TS. Both ABI traces had no *observed* native-read overlap; this
is not proof that concurrent FFmpeg access is generally safe.

The earlier complete EOF-idle single-stream path passed. The multi-pin
failure is distinct: graph SetPositions produced native seeks 0.0 then
1.64 seconds, with incorrect/missing video NewSegment. This patch neither
changes multi-pin seek transaction semantics nor claims to fix it.

## Narrow change

- Track every native read (including buffer retry) under streaming_cs.
  Reject a read immediately before the native call if flushing or the
  captured generation changed. Clear the marker on return even for a
  stale generation.
- Publish flushing under the same lock. Initially admit only an active
  single MPEG-2 video pin with no active read and not EOF-idle. Recheck
  generation, state, pin count/connection and active read after downstream
  flush and pin locks; hold streaming_cs across the private indexed
  operation. The reader cannot reenter until that lock is released.
- The native READ_IDLE operation admits only an existing valid, incomplete
  first-pass single-stream original-byte TS index and only target within
  contiguous observed DTS coverage. The key selected by PTS is an actual
  packet key flag and exact byte position, never a fixed frame offset.
  Validate that AVIO reposition is read-free and verify its exact tell.
  On rejection, consume the first-pass index but do not move AVIO. If a
  byte seek was attempted and failed, report failure; the caller invokes
  the ordinary timestamp seek outside streaming_cs. That ordinary seek
  resets FFmpeg and Wine packet/BSF state on success. No generic fallback
  can occur inside the private operation.
- The existing complete EOF_IDLE path, original-byte/metadata guards,
  one-shot index consumption, and ordinary seek path remain. Unsupported
  formats, multi-stream/pin, active/read-overlap, gaps, invalid metadata,
  stale generation, lost connection and outside coverage cannot opt in.
  This does not fix the preexisting ordinary seek/read race.

## Verification

`scripts/tests/wine68-seek/test-read-idle.py <applied-source> <FFmpeg-6.1.1-build> <fixture.ts>`
extracts the actual applied Wine index/seek functions and the PE admission,
publication, read/retry and fallback statements. The FFmpeg build must
provide libavformat/libavcodec/libavutil static archives. The fixture is
the authenticated run's `seek-current-evidence/single/seek.ts`.
The test pins its SHA-256 above.

The native test calls actual FFmpeg 6.1.1 (libavformat 60.16.100) through
a finite-reader model with Wine's 0x40000 cache, reproduces baseline P43,
then selects exact I40 with zero AVIO read callbacks during the indexed
operation. A forced byte-seek failure never calls generic fallback inside
the private operation; an explicit ordinary seek restores the generic
path outside it. The PE model executes exact extracted source statements
with lock/callback stubs, testing overlap, recheck and stale retries.
Source-extracted tests do not substitute for a full build or runtime.

The diagnostic candidate at `2e4be8083105cc4b0d78220f5665ab6ad5999109`
uses the exact product patch and the same original #68 patch tree plus
0115 (`fa5209f2a5b46572f064a5ad41cbf97211dc6ed4`). Strict cumulative
check/apply completed 106 patchsets / 658 files. Its full hosted build
[51996835019](https://github.com/CaskPort/wine/actions/runs/51996835019)
and actual PE32/PE64 fresh-prefix boot passed. Exact sealed archive replay
[52004761968](https://github.com/CaskPort/wine/actions/runs/52004761968)
passed EOF-idle 2/2 and read-idle active single pin 2/2. Previously P43
was delivered first; the candidate delivered exact compressed I40 at
16356, then all 344 visible frames 40–383 with no timestamp error on both
ABIs. One native seek and no observed reader or callback overlap were
recorded. Artifact 17934650483 SHA256
`94ea08acc14c0a911853e8ea7592275b2be308a2a3a6bb963029b273d680e5b3`.
This product-only branch retains the exact patch, but normal PR build
and actual product archive replay are separate checks. The six prior
multi-pin failures remain unresolved, and none of these tests proves
concurrent or arbitrary seek safety.
