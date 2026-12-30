# RTSP live-source replacement on Wine 12.0-rc1 (#58)

## Scope and dependency

This is the clean product replacement for the older develop-based
[#58 draft](https://github.com/CaskPort/wine/pull/58), stacked on the
exact [#68 media candidate](https://github.com/CaskPort/wine/pull/68)
(`a6941b550cd151c31ba0e4f8d6ee0eb9e210b54b` on pending #59).
It is **not** an additional RTSP patch to merge alongside #58.
The older draft includes diagnostic workflow/probe changes and
records earlier Wine 11.21 evidence; keep that history separate.
This payload contains no diagnostic workflows or test harness changes.

The source patch is byte-identical to
[GE commit e7360e51](https://github.com/GloriousEggroll/proton-ge-custom/commit/e7360e51a3ee1ccdba76829da8617fb1eb3f663c)
and the replacement previously proposed in #58 (blob
`bae6adbb6bd14776edccd0da3770e4079b5f8d4e`). Remove the old 0104
network-loading workaround (blob
`7478ae9d03ffcf99d86108fc101576f9618ca412`), rather than stacking it:

- Only RTSP-family URLs (case-insensitive rtsp/rtspt/rtspu) without
  a duration advertise `MFMEDIASOURCE_IS_LIVE`.
- Only confirmed live sources omit the immediate Play-time WAITING
  notification; finite, unconfirmed, missing-source and failed
  characteristics queries retain it.
- Leave the ordinary source-open network state IDLE behavior in place.

Use the exact #68 base because its 0108 patch also changes
`dlls/winedmo/media_source.c`. This preserves the actual tested
cumulative media-source post-image rather than claiming that an
independent #59-only build has identical runtime behavior. No changes
to #68's eight media patches are included.

## Candidate source verification (no new Wine build)

Exact #68 baseline and replacement candidate both passed strict
dry-run and cumulative real application (106 patchsets / 657 patch
files). The 601 touched-source paths were compared independently:
only `dlls/mfmediaengine/main.c` and
`dlls/winedmo/media_source.c` changed. Their baseline and candidate
Git blob IDs are:

| File | Baseline | Candidate |
| --- | --- | --- |
| mfmediaengine/main.c | `0be6d35d5631448f786da66006b1b2caf0ee8b82` | `7ee41f6c7ed87199e3d549eef7b8e5255abe3370` |
| winedmo/media_source.c | `5010bd9d23809e96664642ebeabb5c2c99cc68d9` | `6b181715377269bf3781a3f6b275c1023407bff1` |

All ten post-images pinned by the actual diagnostic producer's
[source guard](https://github.com/CaskPort/wine/blob/bbb98d6b200786e751e50a7730db67e606febfba/.github/workflows/wine68-rtsp-live-build.yml)
match the clean product source, including the eight other media
files:

```
0a62c54a155c1712b2f221bf20e43d0ba57af6d7 dlls/winedmo/main.c
84c9dc54d55f8c6f8024215e98fffbf43348809d dlls/winedmo/unix_demuxer.c
b5bc97599eeaa813e8923270ed5ef75409ad48c5 dlls/winedmo/unix_transform.c
55156bd7e996b12be939cde08969ae18570453d0 dlls/winedmo/unixlib.h
a9d7d5c13ac1d03b4045383a380bfb5059f36b0b dlls/winedmo/video_decoder.c
838e39a5de4bccc91897a5f170b4b513d7433d12 dlls/winedmo/winedmo_private.h
b601d60b67d38862ae963beeb324edc0a0d0df77 dlls/winedmo/winedmo_quartz_parser.c
1ec4e4f62ee45c24b1f61762311df457f5f442d8 include/wine/winedmo.h
```

A separate local synthetic C control compiled verbatim policy
fragments from the actual baseline and candidate source. All 19
candidate controls passed, and seven original-policy cases failed
as expected (four live RTSP scheme/case cases, two live immediate
WAITING cases, and the infinite-duration network-state case).
Finite and non-RTSP sources, malformed/missing URLs, missing
presentation source and failing characteristics queries retained the
expected behavior. These are source-policy controls, not a Wine
runtime test.

## Actual hosted evidence (same diagnostic package, not new candidate)

The exact #68+RTSP diagnostic producer
[51627833790](https://github.com/CaskPort/wine/actions/runs/51627833790)
completed a WOW64 build, both fresh PE startup checks, finite/live
startup comparison, and local TCP RTSP same-flow stall/recovery
using the original #58 probes pinned to
`24b97b6ac9629e4f218c98b06f08391c88792eb4`. Its patch-tree ID was
`a46bb4187d83ca24c8ecc119c31c3ab651435183`; its sealed archive
artifact 17788561820 had inner SHA-256
`35ed5a9226722e1919018e66d9a0841575ad427d028e9399f4ee2ed25016cc90`.
Finite MP4 retained immediate WAITING; the live RTSP source
suppressed it; each delivered four advancing decoded frames.
The local stall held the same RTP flow about 5.5 seconds and then
observed resumed RTP and four further decoded frames; leaky and
no-resume negative controls were rejected.

The subsequent broad archive-only combined regression
[51636984839](https://github.com/CaskPort/wine/actions/runs/51636984839)
had two additional DirectShow phase timeouts, PE32 MPEG-2/MPG
and PE32 WMV2/ASF, after the expected 12 frame observations but
before the completion witness. Those historical failures remain
red; this is not a claim that the whole original matrix passed.

A targeted replay of that **same** sealed archive
[51638978473](https://github.com/CaskPort/wine/actions/runs/51638978473)
then passed all four fresh/warm cases under their original 14s/26s
timeouts, with exact 12 frames each, completion and rc0, no extension.
Artifact 17789808551 SHA-256
`3d36bea6b78633b5fe745a5634edc8d4ab5cabf1f2972ceff9b25794c2fe3c0b`
was independently inspected. This is separate successful targeted
evidence, not a rewriting of the earlier red run.

No new clean-product Wine package or runtime was built here. Actual
VRChat/AVPro, other transports, assembled Proton, deployment and
release remain outside the verified scope.
