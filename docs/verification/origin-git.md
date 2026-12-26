# Offline Git origin snapshot receipts (A4)

`scripts/origin-git.py` complements the four-snapshot region comparator.
It verifies **local Git object identity**, not semantic fidelity or remote
repository ownership. A caller explicitly supplies a local SHA-1 Git
repository, a full commit object ID, and one canonical relative source
path. The tool rehashes the raw commit, exact selected parent, and each
raw tree object along that path. It checks the leaf mode and Git blob
object ID at each boundary; symlinks, submodules, missing paths and
ambiguous merge parents fail closed. A merge commit needs `--parent`, and
that object must be one of the target's direct parents. A single parent
is read directly from the commit header; no branch/tag selection or
divergence-minimizing search is performed.

The tool disables replace refs, lazy fetching, and all transport
protocols, and never modifies the source checkout or its Git directory.
A missing local object is an error, not a request to fetch anything.
For a shallow/partial repository with the commit and tree chain present
but the blob absent, exact previously recovered source bytes may be
supplied: recomputing their Git blob hash against the authenticated tree
entry establishes the object identity without storing or fetching them.
A Git object ID proves content identity under Git SHA-1 assumptions,
not a signature or ownership of a remote GitHub namespace.

## Export local blobs

```bash
python3 scripts/origin-git.py \
  --repo /path/to/local/valve-wine \
  --commit b2a834d2913401fadb885a81b8762ffe54bf7fa1 \
  --parent ad268b2082d5880e6d2e58eb5f435f3870cc1744 \
  --path dlls/winegstreamer/audio_decoder.c \
  --out-dir /path/outside/source/new-origin-snapshot
```

This creates a **new** output directory outside the source checkout,
Git directory and common Git directory, containing `before.source`,
`after.source` and `receipt.json`. It does not overwrite an existing
directory. Omit `--out-dir` to inspect the local object receipt on
stdout without writing any files. Both blobs must exist locally.

## Verify previously recovered snapshot bytes

```bash
python3 scripts/origin-git.py \
  --repo /path/to/local/valve-wine \
  --commit b2a834d2913401fadb885a81b8762ffe54bf7fa1 \
  --parent ad268b2082d5880e6d2e58eb5f435f3870cc1744 \
  --path dlls/winegstreamer/audio_decoder.c \
  --before /path/to/before.source \
  --after /path/to/after.source
```

Verification is read-only and requires both regular supplied files.
On success stdout contains deterministic JSON: schema, object format,
commit/parent, all direct parents, source path, tree chains, raw byte
lengths, Git blob OIDs and SHA-256 values. The `byte_source` field
distinguishes locally exported objects from supplied bytes matched to
the authenticated local Git tree. Failure is nonzero with
`status: UNVERIFIED` on stderr and no successful receipt on stdout.

## Use with the region comparator

For a Valve `git-parent` input to `golden-diff.py`, enter the verified
`origin_parent` as `origin.base`, and `origin_commit` as both
`origin.ref` and `origin.target`. Set the canonical repository label
from separate provenance evidence (the local receipt does not
authenticate a host or namespace). Use the exported or supplied
before/after source files and their receipt SHA-256 values as the
origin snapshots. Keep the origin receipt beside the manifest for
review. The region comparator's own result remains
`supplied-receipts-only`; it does not invoke Git origin verification
automatically or upgrade the result to authenticated semantic fidelity.
Candidate prefix replay/receipts remain independently required.

This tool covers one exact path across one actual Git parent/commit
boundary (both paths must be present and regular). It does not recover
renames, patchset-wide provenance, GE's pp-check cumulative preparation
or source application order, does not calculate a golden diff itself,
and does not change A3 origin declarations or synchronization.

## Independently verified historical origin example

For the documented [Valve b2a834d](https://github.com/ValveSoftware/wine/commit/b2a834d2913401fadb885a81b8762ffe54bf7fa1)
Opus change, the local Git repository contained both exact commits
and their tree paths, but not the blob objects. Local export correctly
failed offline. Supplied before/after bytes recovered earlier were then
verified successfully against the raw rehashed Git commit/tree chain:

- Parent `ad268b2082d5880e6d2e58eb5f435f3870cc1744`,
  tree `f9428d6fe26322b7193d55fd14f3ce610d3ce7d3`.
- Commit `b2a834d2913401fadb885a81b8762ffe54bf7fa1`,
  tree `17cdbe2c674b28591fa4c49973663961bc26527e`.
- Path `dlls/winegstreamer/audio_decoder.c`, regular mode 100644.
- Before: Git blob `2b1ca93e54a657dd21e1a8ee80fadf35b8758d46`,
  22703 bytes, SHA-256
  `5f9e48655581385949eb99cac40e214b316201c4eaf3f5812a8495656a3bdb50`.
- After: Git blob `c3526b6f521d531a2bf1e3f0bbfe25718580f63a`,
  22942 bytes, SHA-256
  `b58c5bcaeeae6ce3aba30a13bfd9c21fc9f727d079f0b3e6584179837e7962d1`.

No objects were written or fetched to complete this receipt. This
establishes the exact individual origin source bytes, not a pin for
the whole Valve patchset. The historical A4 0303 region remains
unpairable because the candidate lacks the source table.
