# A4 bounded golden-diff region comparison (issue #31)

This is the first offline comparison step, not a full patchset census or
semantic certification. It consumes **four real source snapshots** of one
explicitly anchored region: origin immediately before and after the target
change, and candidate immediately before and after the target change.
Both preceding stacks must have been applied in their real order.

For a Valve commit, use its exact Git parent and commit. For GE patch
sources, use the existing Proton pp-check preparation/fuzz mechanism to
obtain the cumulative origin before/after; a stand-alone patch hunk is
not a replacement. For the candidate, use the Wine apply-patches.sh
strict stack and capture before and after the target. This tool does not
reimplement either patch application engine.

`scripts/golden-diff.py` validates the supplied local snapshot and ordered
receipt file SHA-256 values before comparison. For a patch stack the
applied prefix must be an exact prefix of the supplied resolved ordered
patch inventory, and the next record must be the target hash/path.
This is consistency checking of **caller-supplied evidence**, not remote
authentication or a replay of the verified tree. The caller must preserve
the exact source refs, parent relationship, full order, applied settings,
base and logs. Never choose a reference by minimizing divergence.

## CLI and result meanings

```bash
python3 scripts/golden-diff.py /path/to/manifest.json
python3 scripts/tests/test_golden_diff.py
```

The manifest JSON format (all hashes below are illustrative placeholders):

```json
{
  "version": 1,
  "origin": {
    "repository": "https://github.com/ValveSoftware/wine",
    "base": "<40-hex exact parent>",
    "ref": "<40-hex exact commit>",
    "method": "git-parent",
    "target": "<same exact commit>"
  },
  "candidate": {
    "repository": "https://github.com/CaskPort/wine",
    "base": "<40-hex pre-overlay source>",
    "ref": "<40-hex patch inventory ref>",
    "method": "strict-apply",
    "target": "patches/example/002-target.patch",
    "target_sha256": "<64-hex target patch digest>",
    "prefix_count": 1,
    "prefix": {"path": "applied-prefix.sha256", "sha256": "<64-hex>"},
    "order": {"path": "resolved-order.sha256", "sha256": "<64-hex>"}
  },
  "region": {
    "path": "dlls/example/example.c",
    "start": "static int example(void)",
    "end": "/* unique following boundary */"
  },
  "snapshots": {
    "origin_before": {"path": "origin-before.c", "sha256": "<64-hex>"},
    "origin_after": {"path": "origin-after.c", "sha256": "<64-hex>"},
    "candidate_before": {"path": "candidate-before.c", "sha256": "<64-hex>"},
    "candidate_after": {"path": "candidate-after.c", "sha256": "<64-hex>"}
  }
}
```

For a GE side, use the same fields as candidate with
`method: pp-check-fuzz`, recording its actual conditional resolved order.
Receipt files use the usual `sha256sum` format (digest, two spaces, relative
patch path) in application order. Both start and end anchors must be
unique full lines in each snapshot. Regions containing conditional
preprocessor branches, input conflicts, missing/moved/ambiguous anchors,
malformed or incomplete receipts, or no origin effect within the declared
region are unpairable rather than green.
This initial contract is intentionally explicit-region, not a general
C parser or whole-tree comparator.

The comparator uses three-way Git merge-file to transport the exact
origin text effect onto the candidate prefix. It performs no whitespace
or comment stripping. An overlapping edit is `conflicted`, not a
guessed pair. If the transported text disagrees with the actual candidate
after-region, the region is `diverged`. If it agrees, the result is
`clean` when before-regions were identical or `drift-only` when they
differed. These labels are **textual and region-local**; none asserts
functional equivalence, safety, or completeness for a full patchset.
The process exits 0 only for clean/drift-only and 1 for diverged,
conflicted, unpairable. JSON records hashes and limited scope, not an
A3 origin declaration upgrade. No sync workflow is changed.

## Independently replayed historical witnesses

The historical candidate is [93257c3](https://github.com/CaskPort/wine/tree/93257c3235124f797abb16200b183ab642aea29b),
tree `9a926354522072f97e3865a13857279ac73a0444`,
patch tree `a7de051a12ec754763ca36ba308b738d2c98baec`.
Its actual 650-patch ordered inventory SHA-256 is
`9d36d92f3904ceec482326bc36b462712a538f3d6a4362ffe8fe0111595e7c9a`.
Two prefixes were strictly replayed in that isolated checkout and their
receipts independently compared byte-for-byte to the relevant inventory
prefix. No compile or runtime claim follows.

### GE 0092: reduced historical divergence fixture

The source hunk in [GE 50e528a](https://github.com/GloriousEggroll/proton-ge-custom/blob/50e528a245e02a3d32b5635b06b4558f2be4729d/patches/wine-hotfixes/wine-wayland/0092-winebus-Implement-PROTON_NO_STEAMINPUT-support.patch)
has blob `fff3aa64166489db50f3e1105630d90b70d3eff1` and is byte-identical
to the original Wine import at [234e41e](https://github.com/CaskPort/wine/blob/234e41e4a8b9bea1e1d25c800341edb9afef5615/patches/ge-wine-wayland/0092-winebus-Implement-PROTON_NO_STEAMINPUT-support.patch).
It inserts a guard in the Steam Input virtual-controller branch of
`udev_add_device` and closes the file descriptor. The historical candidate
instead inserts the guard in `process_monitor_event` under
`else if (!devnode)`, with no close.

The strict candidate replay applied 405 preceding patches, receipt SHA-256
`a1dbaaccc912e774c3ac02ae47aaaba9fb8992bb3118ad1d83917df8da8a20c7`.
The complete before/after source-file digests and exact source hunk
digest are in `scripts/tests/fixtures/golden-0092-reduced.json`.
The source-hunk original context occurs exactly once in each real
candidate snapshot and is unchanged; the source changed context is
absent. The independent candidate full-file diff confirms the misplaced
guard. The reduced fixture must return diverged, and restoration of
the origin insertion must return clean. This is a demonstrable placement
difference, not a bug faithfully inherited from GE. Full GE cumulative
pp-check replay at the historical source base remains unavailable, so
the actual full-prefix case is **unpairable** for certification. No
Origin-* fields or lock entries are invented.

### Valve 0303: actual unpairable result

The documented origin [b2a834d](https://github.com/ValveSoftware/wine/commit/b2a834d2913401fadb885a81b8762ffe54bf7fa1)
has exact Git parent `ad268b2082d5880e6d2e58eb5f435f3870cc1744`.
The historical target is
`patches/valve-hack-winegstreamer/0303-expose-opus-decoding.patch`.
The strict candidate replay applied 97 preceding patchsets (203 patch
files), then same-set 0301/0302 (205 total), receipt SHA-256
`913d37808bd5ee07f940bab565d360bace3c0c97dc9229325acbf992ffc85f82`.
Both actual candidate `audio_decoder.c` snapshots have digest
`52c07d46ae777701cc399fec9cdee82a1f36acb42064dea8389bfd773fb5f41c`.
The source commit changes its `audio_decoder_input_types` table, but
the historical candidate does **not** contain that table (only the
AAC registration structure). Whole-file identity across the target
patch is not proof of a pairable omission. The actual CLI emits
unpairable (missing region), not semantic diverged or clean.
