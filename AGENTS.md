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
| Add/change a patch | `patches/<name>/` | see `patches/AGENTS.md` |
| Apply/check logic | `scripts/apply-patches.sh` | see `scripts/AGENTS.md` |
| Sync workflow | `.github/workflows/upstream-sync.yml` | see `.github/AGENTS.md` |
| Daily operation | `docs/AI-OPERATIONS.md` | runbook for humans + AI |
| Wine source | `dlls/`, `programs/`, `server/` | read-only reference |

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
