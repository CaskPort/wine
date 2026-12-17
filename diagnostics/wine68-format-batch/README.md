# Wine #68 sealed media batch

One diagnostic push on dot/diag-wine68-format-batch-v2. Requires exactly one additive commit based on e8d97a18d492ecb64eab5bf172a8eaaad30a934f. No Wine build or Docker. Ubuntu 24.04 hosted job only. Branch name and admission check must agree. Candidate expires 2026-12-19 08:00:02 UTC. Missing, expired or unverified artifacts fail closed. Runner downloads and verifies #68 candidate and boot ZIPs before extracting. No personal files, user media, Wine install or prefix in the evidence upload.

V2 keeps the original archived Wine and playback/oracle checks. The V1 run
terminated with exit 2 before the matrix; that run did not isolate the failing
command. Use the same prefix start as the known-good MPEG-1 job and omit the
separate `wineserver -p` invocation. `startup.tsv` records setup and matrix
process exit codes; `probes.tsv` distinguishes an attempted observer from one
that returned. Neither a process exit nor an absent row is a codec result.

## Inventory and comparison

Pinned overlay result dlls/winedmo/unix_transform.c blob 69bdc0453518fb7eb82bb4790ae5721288c70015 lines 135–211 maps PCM, float, A-law, mu-law, MP2/3, AAC, WMA variants, Vorbis, Opus and AC3. Video tries FFmpeg RIFF tags before explicit H.264, HEVC, VP8/9, AV1, WMV1/2/3, VC1, MPEG-4 Part 2, MPEG-1/2 mappings. RIFF candidates and all linked libavcodec decoders are enumerated on the actual runner. FFmpeg CLI format lists include demuxers, muxers, protocols, encoders and decoders. A registration alone gives no Wine playback evidence.

batch.py defines 46 codec/extension combinations. FFprobe records actual container, codec, display timestamps and picture types. Rows are split by API, PE bitness and A/B source. DirectShow uses #67's explicit MPEG1Splitter, decoders, MP2 and RGB32 taps for MPEG-1 PS. The original verify.py and #68 terminal.py check A. B changes ID 49 to 63 and checks its own final packet length. Other DS video rows try AsyncReader and intelligent connection to RGB32. Media Foundation Source Reader negotiates RGB32 or PCM16 mono. API-only successes are identified separately from observed matching winedmo transforms. No assertion about an unobserved decoder, hardware acceleration, standalone MFT, Media Engine, AMStream, DirectDraw, GStreamer, network playback, or other codec/container combinations. DS audio-only routes are untested. WMV3, VC1, WMA Pro, Lossless and Voice have no synthesis recipe. No bundled media.

Video A/B changes only the last logical ID. All frames must match the host-decoded source order. Display times must increase and match normalized host PTS within 1 ms. A missing individual source PTS uses the declared 25 fps grid and remains null in source_pts. MPEG-2 TS requires actual B pictures. Audio uses six ordered tone segments, changing only the final frequency. It tests PCM duration, segment identity, timestamp progress and EOF, not bit accuracy or individual final PCM samples.

## Gate

Probe exit 0 still needs content, timestamp and completion checks. Exit 77 is limited to named unsupported negotiation outcomes or layout, never allowed for the MPEG-1 DS anchor. Other failures, hangs and missing evidence fail. NOT_RUN denotes absent encoder/recipe, or pending work if interrupted. Both halves of a pair must agree. Require both PE architectures, all four MPEG-1 DS controls, at least one successful B-picture A/B pair per architecture and successful MF audio and video pairs per architecture. Require BATCH_GATE_PASS and successful evidence upload. A green job can contain unsupported or ungenerated optional routes. Consult matrix.json, summary.md and decoders.json for coverage. Each probe has a 14 s timeout plus 2 s kill grace. Batch stops scheduling at 1650 s. Partial results persist after each probe. Job timeout 50 minutes.

For source-only checks, copy this directory into a disposable directory. python3 negative.py exercises the oracle. python3 batch.py --fixtures generates and validates synthetic streams without invoking Wine. bash compile.sh cross-links the four observers only. The archive and live route checks require the authorized workflow.
