# Wine68 terminal clock and native Pulse timing discriminator

This diagnostic is not a product fix. The exact prior runtime run
51992360827 (head `4f4e6e6deaef1751da74018e8c3fd0ba30f0e3d2`) failed in
four immediate Stop/Reset lanes: PE32 no-trace/trace captured 143040/143040
of 144000 ordered frames; PE64 captured 143280/143520. All four separate
monitor-hold lanes and both native controls captured the exact full PCM.

The authenticated evidence ZIP has artifact ID 17932860165, size 30119,
SHA256 `29cb04744d2d113568f0ea1f93e700bb0a9cfb9383e6170853f02d6160068e98`.
`retirement_replay.py` replays exact published numeric rows and verifies
source hash `d318edcb9b6bc0dfde490cde406cb9598e727e3bff77acc41373a78bba17fe67`.
The old timer requests timing first, then writes and performs nominal
retirement up to locally admitted bytes. Position is written minus held.
At the exactly matched terminal event, all four traces have IO313 vs
request IO312, no valid current timing. Both immediate Stop requests are
recorded 1 us after terminal event, and neither has a qualifying intervening
row. Hold lanes have 5/6 later fresh rows, with Stop 85940/86548 us after
terminal. The PE32 exact hold has *no* fresh `read == write && !playing`
observation; PE64 has two. The source can inject silence after an underrun.
Consequently even the seemingly conservative queue-empty condition is
not a proven common product retirement criterion.

PA timing docs describe read/write as playback buffer indices, playing as
not underrun and data being passed to the device, not actually already
played, and since_underrun as bytes handed to the sink (meaning changes with
playing). Timestamp, sink latency and transport estimate do not attest
physical receipt; stale, corrupt, or generation/IO-mismatched snapshots
must not be treated as proof. Corrected write-index in a callback is not
proof the associated read index reflects later I/O.

The new standalone native probe is intentionally a simple one-epoch,
same-rate, no-rebase, exact sequential PCM writer. It adds an asynchronous
timing request immediately before the final write, waits for the callback,
then requests again after the write. It records both snapshots, and a later
fresh queue-empty snapshot, with independent monitor receipt counts at
observation. It then holds only until **observed exact PCM**, not a fixed
sleep, before ordinary native drain/disconnect. There are two lanes:
reference and force/prewarm, both on private virtual sinks with exact
stimulus hash and recorder/route checks inherited from the previous test.
A monitor receipt can lag physical sink delivery; the only claim is what
was observed by the independent recorder. A test without an early receipt
lag is not a counterexample. No timing estimate or queue check is a new
product invariant. Local compile passed; local native execution was
blocked by AF_UNIX socket creation (Operation not permitted), so no local
runtime result is claimed. Hosted execution runs against exact PA 16.1.

What a defensible subsequent repair must prove:

- The application byte timeline and PA byte timeline have a tested mapping,
  including write errors, silence, rebase, reset, suspend, pause and rate
  transitions; logical completion must not get ahead of that valid mapping.
- A fresh after-write observation is a necessary discriminator, not itself a
  device consumption proof. A queue-empty policy may miss intermediate states
  forever under periodic silence admission; avoid a permanent completion stall.
- Preserve explicit Stop/Pause (cork now) and Reset (drop) semantics; do not
  secretly drain, block Stop, or delay with fixed padding/sleeps. Preserve
  existing regular, guarded, direct WASAPI and WinMM routes and rate controls.
- Native PA and virtual monitor are not Windows endpoint semantics. A true
  product clock change requires ABI/runtime/latency and reference-contract
  checks. Do not infer physical latency or audio quality from this fixture.
