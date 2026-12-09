# .github/ — CI (upstream tracking only)

## OVERVIEW

`workflows/upstream-sync.yml`: weekly window (Sat 00:00 JST) fetch → FF
`upstream` → merge to `develop` → patch dry-run → push, or conflict branch
+ Issue. `master` advances only by PR from `develop` after
`apply-patches.sh --check` green (FAILED=0/OBSOLETE=0).

## WHERE TO LOOK

| Task | Location |
|------|----------|
| Sync job | `workflows/upstream-sync.yml` |
| Failure logs | `sync.log` artifact (14-day retention) |

## CONVENTIONS

- Cheap gate before push: dry-run passes or nothing is pushed.
- `cancel-in-progress: false`; full clone (`fetch-depth: 0`).
- Issue per upstream SHA (comment on existing, don't duplicate).
- `workflow_dispatch` with `dry_run` input for safe rehearsal.

## ANTI-PATTERNS

- Force-pushing `master`/`develop`/`upstream` from any job.
- Auto-merging the conflict fix PR (human or verified AI reviews).
- Editing `/schedule` to fire outside the Sat 00:00 → Mon 23:59 JST window
  without a matching `AGENTS.md` BRANCH MODEL update.
- Adding build jobs here — sync is fetch+check only (cheap→expensive).
