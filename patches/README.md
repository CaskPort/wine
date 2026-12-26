# patches/

Custom patchsets applied on top of upstream Wine.
`master` tree stays clean (upstream files + overlay only);
patches are applied at build/test time, never committed as edits.

## Layout (staging-style, Proton-GE compatible thinking)

```
patches/
  series.conf          # apply order, one <name> per line
  <name>/              # one feature = one directory
    definition         # metadata (required)
    0001-*.patch ...   # unified diffs, -p1, sorted apply
  _example/            # disabled scaffold (commented out in series.conf)
```

## definition schema (v1, plain text `Key: value`)

```
Feature: short slug, same as directory name
Description: 1-2 sentences, what and why
Author: name <mail>
Upstream-Status: none | submitted <url> | accepted <commit>
Depends-On: other patchset names, comma separated (default: none)
```

`Upstream-Status` is the deprecation path: a patch accepted upstream
should be removed here (code is liability, not asset).

## Rules

- One patchset = one concern. Never mix unrelated fixes in one dir.
- Patch files: `git diff` / `git format-patch` output, `-p1` strippable,
  LF endings, no generated files (`configure`, `*.spec` outputs, etc.).
- Numbered `NNNN-*.patch`, applied in shell sort order.
- Never edit Wine source directly on `master` for a change that belongs
  in a patchset — future you cannot rebase what was never isolated.
- New patchset: `scripts/new-patchset.sh <name>` (scaffolds + registers).

## Verify

```bash
scripts/apply-patches.sh --check   # dry-run, tree untouched
scripts/apply-patches.sh --list    # resolved order after -W filters
```

## Origin declaration lock (A3, declaration-only)

For a patchset with an explicitly researched immutable origin, add **all four**
of these fields to its `definition` (one field per line):

```
Origin-Repo: https://github.com/OWNER/REPOSITORY
Origin-SHA: <full 40-character lowercase commit SHA>
Origin-Range: <full start SHA>..<same SHA as Origin-SHA>
Origin-Base-SHA: <full 40-character lowercase base commit SHA>
```

Use `Origin-Range: none` for an explicitly identified source snapshot rather
than an extracted commit range. A range's end must equal `Origin-SHA`, and its
start must be distinct. SHA fields require nonzero full SHA-1 object names;
tags, branches, abbreviated values, and malformed or partial declarations are
rejected. For GE, the base is the pinned Wine commit, not the GE-Proton
repository commit. For Valve, the range/base identifies the source extraction
boundary, not a SHA selected to make the current candidate look similar.

The lock covers active patchsets in exact series order. It records the series
and definition SHA-256 digests, plus only explicitly declared origin fields.
No declaration produces `UNKNOWN`; a complete syntactically valid declaration
produces `DECLARED_UNVERIFIED`. The latter is **not** a proof that the objects
exist, the range is ancestral, the origin matches every file, the patch is
faithful, or the code is correct. Disabled patchsets are not in this active
census. Legacy prose and ge-harvest's range report are not automatically
promoted to immutable per-patchset origins; preserve the original evidence
until the corresponding source can be identified without guessing.

Regenerate after changing series or any active definition, and review the
generated lock diff in the same change:

```bash
python3 scripts/origin-lock.py --generate  # explicit atomic lock update
python3 scripts/origin-lock.py --check     # read-only exact comparison
python3 scripts/tests/test_origin_lock.py
```

The CI gate fails on a missing or stale lock, not on unknown provenance.
This is the A3 declaration slice of #31; it does not perform A4 cumulative
golden diff, calculate Δ-hashes, classify MECHANICAL/ADAPTED/DIVERGED, or
change upstream synchronization.
