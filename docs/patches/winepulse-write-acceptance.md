# WinePulse: retain rejected render writes

## Scope

Separate local render admission issue; **not a repair for terminal playback
loss in #68**. The prior diagnostic run 51992360827 established all four
immediate Stop/Reset routes missed PCM tails although all four monitor-hold
routes returned exact PCM. This correction does not change that clock or
attempt to establish hardware playback completion. Do not claim it fixes
that receipt or the multi-pin MPEG issue.

One `pa_stream_write()` call succeeds or fails before any media admission
for the synchronous validation paths in PulseAudio v16.1 source
[`stream.c` L1497–L1645](https://github.com/pulseaudio/pulseaudio/blob/v16.1/src/pulse/stream.c#L1497-L1645)
(blob `0aa6273969a876f8a076203de83473c6b8486612`): all `PA_CHECK_VALIDITY`
checks happen before the memblock send and write-index/request corrections;
0 is returned after memory submission. The documented NULL free callback
copies data; it does not retain the caller's volume scratch. `pa_stream_writable_size`
returns `(size_t)-1` on error (`stream.c` L1704 onward). Neither API success
nor a copied memblock is proof of eventual sink delivery; asynchronous
transport failures remain separate.

The extracted current source ignores the nonzero `write_buffer` result for
each ring chunk, consumes `pa_held_bytes`/advances offset, and the prior
admission guard therefore retires those rejected samples. Volume scaling
mutates original ring bytes before the write; retrying the same buffer
without preserving it double-scales. This is separately reproduced even
with intentionally unconnected actual libpulse BADSTATE, not proof that an
ordinary Wine application naturally encounters this failure.

## Narrow correction

- Preserve pending counters and PA offset on failure for each individual
  ring chunk. If the first wrap chunk was accepted, commit only that chunk;
  if the second fails leave its original bytes pending for retry. Preserve
  rebase-on-read until the first actual successful write.
- Unity volume continues direct copying by libpulse. Any adjusted or muted
  write uses a per-stream scratch buffer, lazily grown by `realloc`, never
  touching still-pending original application PCM. Allocation failure leaves
  the previous scratch, original ring/counters/rebase untouched. The scratch
  is not the app's independently locked `tmp_buffer`; success bytes use the
  existing format conversion and volume arithmetic unchanged. Release frees
  this allocation once; existing Stop/Start/Reset/rate paths can reuse it.
  New writes copy originals first so retained old scratch has no audio effect.
- Reject writable-size error/unrepresentable size; align a finite writable
  request to complete frames and refuse an unaligned direct write before
  transformation. A failed underrun prebuffer write leaves its flag and
  pending audio unchanged, and a failed prebuffer allocation/growth retains
  the prior global silence allocation. Successful buffering is unchanged.
- The previous `winepulse-local-admission` timer bound is **required**. A
  standalone counter fix without it still lets the unconditional old timer
  retire unaccepted bytes, invalidating ring lifetime. This patch applies
  syntactically to the older source too; that does not imply safe behavior
  without the required dependency. No timing-witness instrumentation belongs
  in the product patch.

No new delay, drain, audio padding or hardware backend. Existing haptic,
rate, Reset and explicit Stop/Pause contract is unchanged; existing issues
with reset/flush error reporting or asynchronous transport loss are not
newly solved. Existing logic for successful writes may still retire before
physical playback; this patch does not make that stronger claim.

## Verification

Exact current #68 head `a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b`, tree
`fb87cbc7f0ff8e50307f08c0f3b945d407866797`, original patches tree
`21edd64509f8e9e673a0c531032483a724ab5b00`. Applied original `pulse.c` SHA256
`8f472b3356118fd97d661b91fffb9a0e8755c10f4fa8640f800e81ee7b219f95`.
The earlier admission-guard source SHA256
`6c7be10e860b2c93065b760a22e58b8ef14f1e5e0ed3e17a43e26320cde4d317`
is reproduced by applying that guard to #68. Candidate SHA256
`0ef2ba19e7de54d078a80826e903d011df5cd17036a460e59728ade256450d4a`.

Run after strict patch application, with exact source including `mult.h`:

```
python3 -B scripts/tests/winepulse-write-acceptance/verify.py .
python3 -B scripts/tests/winepulse-write-acceptance/verify.py . --native
```

The verifier reverses only the candidate patch in an isolated temporary
source copy, pins actual old/new source and original companding header,
compiles actual source functions and guarded timer fragment, verifies the
old candidate test fails on the expected first write error, then tests the
new implementation against deterministic injected transport/allocation
outcomes. It also executes actual unchanged Start/Stop/Reset/rate functions
and the changed release function with distinct backend stubs, not real COM.

- Old red: all rejected bytes falsely retire, and a manual retry of the same
  mutated S16 samples changes 10000→5000→2500.
- Candidate: 10 grouped controls include whole rejection/retry, first/second
  wrap error, rebase, allocator/growth errors, changed volume, silence
  failure/OOM, fractional/error writable request, haptic route, and actual
  source lifecycle (cork/uncork, reset guards, rate transition, scratch free).
- 52 old-success byte-exact format/volume equivalence controls cover all 13
  Pulse sample format enum cases (including existing unhandled BE formats),
  unity, mute, unequal channel scaling, and mixed mute. These are source
  trials with the exact companding implementation, not real format playback.
- `--native` compiles the same extracted old and candidate against actual
  libpulse. Deliberately unconnected stream returns BADSTATE: old retires
  eight rejected bytes and mutates sample values; new keeps eight pending
  and raw unchanged, and repeated direct real API failures keep raw data.
  Local actual libpulse 17.0 ABI test passed; run this on hosted 16.1 too.
  No daemon, socket transport, fault hook, real Wine failure or PCM playback
  is claimed from this lane.

Native x86-64 source controls passed locally, including ASan/UBSan with LSan
unavailable under tracing sandbox. Native i386 libc headers are unavailable
locally. A full candidate build and actual PE32/64 Wine application routes,
normal/forced audio, pause/rate/reset/volume and nonunity companding paths
must still be verified independently; injection is not natural-failure
reproduction. Do not promote this as a terminal-clock/monitor solution.
