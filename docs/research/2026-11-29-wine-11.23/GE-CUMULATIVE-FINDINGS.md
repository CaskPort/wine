# Wine #31: independently attributed GE subsection
Snapshots:
- CaskPort/wine selected series: 93257c3235124f797abb16200b183ab642aea29b (561 GE files of 650 total).
- CaskPort/wine first wholesale GE import: 234e41e4a8b9bea1e1d25c800341edb9afef5615, 2026-10-29 01:51:10 UTC; explicitly says 81 patchsets/770 files imported. Not the selected series.
- GloriousEggroll/proton-ge-custom latest default-branch commit at/before that timestamp via GitHub API: 107d34ec7c562c56448ab59f13b3f2d88d056e81. Its Wine gitlink is ValveSoftware/wine@c53678ab22a85f0fad3588dd34f0452a463bd015; confirmed Contents API.
- Later GE comparison under triage: 50e528a245e02a3d32b5635b06b4558f2be4729d, ValveSoftware/wine gitlink 0be231deb686bc9c9dd15dae836baa5b3b02150e.

Historical origin anchor is exact bytes: first Cask import blob hashes to exactly one GE historical patch path. Do not infer an exact source from the historical date alone. Join first Cask to current Cask by exact path (423), then a separately marked unique same-directory path with only a changed four-digit ordinal (32; inferential history linkage, not Git rename proof). Historical edit comparison reports path→normalized +/- lines. Byte and line equality are not blanket semantic certificates; the cumulative targeted results below are stronger.

| Join tier | Files | Bytes equal | Edit lines only equal | Edit lines differ | Parse failures |
|---|---:|---:|---:|---:|---:|
| Exact path | 423 | 209 | 97 | 114 | 3 |
| Unique ordinal-only | 32 | 16 | 7 | 9 | 0 |
| Total anchored | 455 | 225 | 104 | 123 | 3 |

106/561 remain unanchored in these two tiers. In the same-path population of 423: 209 bytes unchanged both sides; 204 change on Cask only; 10 change on both. For all 455: 225 unchanged both; 217 Cask-only byte changes; 13 both. Comparison vs the later GE snapshot is not a test of prior import correctness. Of 141 edit differences vs later GE: 112 anchored Cask-only changes, 11 anchored changes on both sides where there is also a Cask difference vs the historical original, 2 with Cask edit lines equal to historical source (overlay 0007 and share-selected-cursors), 16 not historically anchored.

## Replayed prefix effects
Historical GE recipe `patches/protonprep-valve-staging.sh`: reset Wine, revert e813ca5771658b00875924ab88d525322e50d39f, copy wineopenxr, apply lexical wine-wayland, SNI EM 0001, then Wineland, then remaining EM. Replayed all 251 GE wine-wayland patches through 0299 with GNU patch -Np1 and zero logged fuzz; offsets allowed. Replayed SNI, Wineland and remaining EM files through 0007. This is not a full GE build. Candidate cumulative source uses all prior ordered patches from selected Cask series.

- **ge-wine-wayland/0092:** mismatched effect. Historical GE `dlls/winebus.sys/bus_udev.c` places filtering in `udev_add_device` under Steam Input VID/PID and input-subsystem matching; candidate `process_monitor_event` inserts it in the missing-devnode branch. Also candidate return skips the common unref.
- **ge-wine-wayland/0191:** inherited behavior. GE and Cask cumulative postimages of `dlls/winewayland.drv/wayland_touch.c` are byte-identical (SHA-256 6bd2e838de8ec376c33808e7a5eb27fbd16c34db554ebb92ce9614c8a30c9b1a) including premature return on changed coordinates.
- **ge-wine-wayland/0299:** inherited behavior in tested functions. `wayland_surface_activate` and `wayland_surface_create_token` are byte-identical after the patch in both prefixes. Fallback passes a possibly NULL token to the listener.
- **ge-em-fixups/0007:** historical exact import. Both cumulative `dlls/win32u/message.c` results have the same suppression predicate and same hardware-send early return, including suppression of uninjected key/button releases while signaled. GE later made an exception for releases in b40909ff (Nov 26). That does not establish owner-death recovery or parity for Wine's other overlay hooks.
- **ge-ds5-haptic/0014:** historical GE file last changed in 2bad907855d2105bbcd0b5f40e138a116eb23509, blob ed97111eb4058c7191fc033b1d7d266eba13fd3a exact at Cask first import. The VID/PID/usage wide while-unlink logic is already present in GE June 30 introduction 6d952dab42647adbacdda5c0f2aa7e9dd7b749be. Separate feature difference: original adds an unconditional skip for non-hidraw DualSense inside registration (independent of generic hidraw-duplicate check); subsequent Cask rebase bb4aa46a93c61e0301c22e0ae75a2f3894609301 drops that addition. Current candidate cumulative postimage only runs its generic duplicate check before creating a non-hidraw device. SDL shutdown remains separate. GE's DS5 stage also requires Staging and video-rework predecessors and was not executed in this targeted run.

No master, external patches, releases, or CI modified by this track.
