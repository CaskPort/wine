# PROJECT KNOWLEDGE BASE

**Generated:** 2026-09-27
**Branch model:** `upstream` (pristine) / `sync|conflict/*` (weekly window) /
`develop` (rolling) / `master` (released)

## OVERVIEW

Personal Wine fork: upstream Wine + custom patchsets under `patches/`,
applied at build time. Weekly GitHub Actions tracking of upstream.

## STRUCTURE

```
./
├── patches/    # custom patchsets (1 feature = 1 dir) + series.conf
├── scripts/    # apply-patches.sh, new-patchset.sh (CUSTOM, upstream never touches)
├── .github/    # upstream-sync.yml (weekly window fetch + dry-run + conflict Issue)
├── docs/       # AI-OPERATIONS.md runbook
├── tools/      # UPSTREAM-OWNED (Wine's own). Do NOT add custom files here.
├── dlls/ programs/ server/ ...  # UPSTREAM-OWNED. Never edit directly.
```

## WHERE TO LOOK

| Task | Location | Notes |
|------|----------|-------|
| Before working on patches | [Patch catalog](docs/patch-catalog/README.md) | Required reading: [patch lifecycle](#patch-documentation) |
| Add/change a patch | `patches/<name>/` | see `patches/AGENTS.md` |
| Apply/check logic | `scripts/apply-patches.sh` | see `scripts/AGENTS.md` |
| Sync workflow | `.github/workflows/upstream-sync.yml` | see `.github/AGENTS.md` |
| Daily operation | `docs/AI-OPERATIONS.md` | runbook for humans + AI |
| Wine source | `dlls/`, `programs/`, `server/` | read-only reference |

## Patch documentation

- Before editing, applying, retargeting, removing, or auditing a patch, read
  [the catalog](docs/patch-catalog/README.md), the affected directory README,
  and every affected patch page. Follow the declared dependencies, source
  evidence, and known validation limits. If a page is missing, inspect the
  actual patch and series and add the missing entry; don't skip the other pages.
  Check the actual diff, application order and target Git tree. The catalog is
  neither approval to make a change nor a substitute for tests.
- Maintain [the catalog](docs/patch-catalog/README.md) in the same PR when adding,
  deleting, moving, or retargeting patches, or when changing a patchset definition
  or application order. It has one page for every tracked patch and a README for
  every tracked patch directory, including disabled and definition-only directories.
- Regenerate from the staged patch/series changes:
  `python3 docs/patch-catalog/generate.py --repo . --staged`.
  Verify before review by adding `--check` to the same command. After commit,
  use `--ref HEAD --check` in place of `--staged`.
- Keep source provenance, patch application, compilation and runtime evidence
  separate. Cite the exact revision, test scope and relevant run when known.
  Don't infer a donor commit, dependency, or successful test from a filename,
  an enabled series entry, or one successful build.

## OWNERSHIP BOUNDARY

- Custom-owned: `patches/`, `scripts/`, `.github/`, `docs/`, root `AGENTS.md`.
  Merge from `upstream` never touches these (upstream has no such paths).
- Upstream-owned: everything else. Edits here belong in a patchset,
  never as direct commits — unisolated changes cannot be rebased.

## BRANCH MODEL

- `upstream`  : winehq mirror. NEVER edited.
- `sync/YYYYMMDD-<sha>` / `conflict/<date>-<sha>` : weekly window only,
  where `.patch` retargeting happens. Disposable.
- `develop`   : rolling target. All PRs (overlay fixes, conflict fixes)
  base here. CI (`--check`, WOW64) gates every merge.
- `master`    : released state. Advances ONLY via PR from `develop`
  after `scripts/apply-patches.sh --check` is green (FAILED=0/OBSOLETE=0).
- Window = Sat 00:00 JST (Fri 15:00 UTC) → Mon 23:59 JST.
  Inside: upstream merge + retarget are allowed. Outside: only landing
  PRs into `develop` and pruning merged `sync/*`/`conflict/*` branches;
  unfinished window branches are discarded and redone next window.
- 3 consecutive red windows → raise an Issue and stop advancing `develop`.

## CONVENTIONS

- Shell: `set -euo pipefail`, `--long-flags`, LF, no `.orig`/`.rej` litter
  (`--no-backup-if-mismatch`). Must pass `shellcheck`.
- YAML: pin actions to `@vN` major, `cancel-in-progress: false` for sync jobs.
- Patches: `-p1`, LF, numbered `NNNN-*.patch`, sorted apply.
- EditorConfig: 4 spaces (Makefiles: tabs). Max line 100.

## ANTI-PATTERNS (THIS PROJECT)

- Direct Wine source edits on `master`/`develop` for changes that belong in `patches/`.
- Custom files inside upstream-owned dirs (`tools/`, `dlls/`, ...).
- `git push --force` on `master`/`develop`/`upstream` (conflict branches only).
- Rebuilding per stage / committing build artifacts or secrets.
- `[skip ci]` in messages — use path filters instead.
- Deleting a failing patch to "pass" — fix or upstream it.

## COMMANDS

```bash
scripts/apply-patches.sh --check   # dry-run all patchsets
scripts/apply-patches.sh --list    # resolved order
scripts/new-patchset.sh <name>     # scaffold patches/<name>/
```

## NOTES

- Upstream remote: `wine-mirror/wine` on GitHub (1-line switch to
  `gitlab.winehq.org/wine/wine.git` when freshness matters).
- Merge conflicts on sync mean overlay touched an upstream path — fix by hand.
- Patch conflicts mean upstream moved — fix the `.patch` files, see runbook.

## Integration branch rules and behavioral TDD

- For PRs targeting `develop` or `master`, deliver fork-specific changes to
  upstream-owned source as tracked `.patch` files in the owning patch series.
  Scratch/work branches may edit source to derive the patch, but those raw
  edits must not be included in the integration diff. Verify the resulting
  tree against the selected pristine upstream and last integrated baseline;
  distinguish genuine upstream sync commits from fork-specific edits.
- Before editing or retargeting a behavioral patch, state its expected
  behavior and record a failing regression or exact known-good comparison.
  Run the same test after the change. Patch application, compilation, static
  checks and mocks do not replace the runtime gate.
- For every affected keyboard, mouse, audio or video path, run hosted virtual
  end-to-end checks before integrating. Separate X11 and native Wayland when
  applicable. Drive input from the outside and observe it at the Wine app;
  for audio, play a deterministic signal and analyze captured PCM for timing,
  channel mapping, dropouts and sample content, allowing declared format
  conversion; for video, verify advancing decoded frames and their content.
  Use hardware only for behavior the virtual setup cannot substantiate
  (for example DualSense haptics). Record missing evidence as unverified;
  do not use a skipped or unrelated check to clear a required gate.

Fork-owned scripts, documentation, CI, and patch metadata retain their normal
editable locations. Do not weaken the upstream-owned boundary above.

- Existing submodule pins are an explicit exception: `develop` and `master`
  may receive a reviewed gitlink-only update to a new exact commit from the
  configured upstream. Record old and new SHAs and run the affected build and
  regression gates. This does not permit changing the submodule source URL,
  adding or removing a submodule, or directly editing or vendoring its source.
