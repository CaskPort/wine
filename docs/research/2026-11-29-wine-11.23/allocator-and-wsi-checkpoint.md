# Wine 11.23 verification checkpoint

These are isolated test results, not changes to the production stack or a release. The [initial handoff](README.md) and original minimal archive/diff are unchanged.

## Media Foundation: three-way allocator test

Same WineHQ 11.23 base (`6a4bd25bb98dd0a840bef4a5ee8e8f4e07f3a987`), same PE32 fixture and fresh prefixes in a Debian QEMU/Xvfb guest. Stock uses the original WineHQ binary; the combined candidate and its allocator variant use the EOF/replay fix. The allocator variant uses [GE 0140 at 60bac79](https://github.com/GloriousEggroll/proton-ge-custom/commit/60bac79e66893e4534bc0248e58508971817ff94) in place of the legacy allocator predicate.

| Candidate | CAN_PROVIDE audio (caller sample / byte) | CAN_PROVIDE video (caller sample / byte) |
|---|---|---|
| WineHQ | no / a7 | no / a7 |
| Old GE allocation | yes / 00 | yes / a7 |
| GE 0140 split | no / a7 | yes / a7 |

All variants booted and completed the fixture with no failures/skips (stock 1093 assertions; old and split 1063 each, each with 12 existing TODOs). In both media types the `PROVIDES_SAMPLES` control used no caller sample, and the no-flags control used a caller sample; both retained byte `a7`. The split also passed the separate EOF replay fixture (256 assertions, no failures/skips). The synthetic audio transform deliberately leaves a caller-provided sample unwritten; this is not a test of actual HereSphere, VRChat, a hardware device, or the D3D video path. Treat 0140 as a better candidate than the legacy predicate for this observed behavior, pending app-level validation.

Fixture PE32 SHA-256: `9e4f3d765738ff62a1c8640f38d0108302cbbd000ae11cfd2f15807c84e286d1`. Split mf.dll under PE32 SHA-256: `706492113d6276e5d6fadc818dd144e2c3fa4e220d9d3adce2fad0e19c971016`.

## Valve graphics/WSI: patch triage, not a runtime result

Analyzed `valve-graphics-wsi/0001` SHA-256 `5f44cf471a2576cd2eabdd2b0735d78f360336c93523542e5fa24960e63952ac`. Against the local cumulative tree immediately before WSI (fork merge `4b23e155e0580434c054f72b8b582a02718a371c` plus locally repaired predecessor groups), per-hunk exact checks yielded 486 forward-only, 16 reverse-only, 47 neither, 1 both. These are application diagnostics, not independent or cumulative apply passes and not the #31 semantic categories.

Compared literal contiguous added/deleted blocks for the 48 neither/both hunks against pristine WineHQ, the fork merge, and the cumulative tree. In the cumulative tree only three had a unique old replacement block and no exact new block. The other 45 were left manual, including additive-only, repeated, or mixed blocks. The three are still not safe mechanical ports: `sysparams.c` changes modesetting defaults and adds policy state; the two `window.c` changes affect surface ownership and the layered-window versus pixel-format path. Keep these with their callers/flag contract and test the transitions. No group was removed, no WSI patch was applied, no WSI artifact built or tested, and there is no decision to update Proton's Wine pin.

Next: group these by behavior, match the Valve source and callers, then compare baseline vs dependency-complete minimal group using a mode-list/mode-switch check and a layered/pixel-format surface check. Keep WSI lexical triage separate from #31's semantic results and distinguish unsupported cases from passes.
