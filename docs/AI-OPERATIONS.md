# AI-OPERATIONS — runbook for humans + AI agents

How to live with this repo day to day. Read before touching anything.

## Mental model (from project knowledge)

- `upstream` branch = pristine upstream, only the sync workflow moves it.
- `develop` = rolling `upstream` + overlay (`patches/`, `scripts/`,
  `.github/`, `docs/`). All PRs base here. All automation pushes here.
- `master` = released state. Advances only by PR from `develop` after
  `scripts/apply-patches.sh --check` is green (FAILED=0/OBSOLETE=0).
  Wine source files on `master`/`develop` are byte-identical to `upstream`.
- Patches live as files, applied at build time — never as tree edits.
  So merges never conflict; only patch application can fail, and the
  dry-run catches it before anything is pushed.

## Add a patch

```bash
scripts/new-patchset.sh my-feature
# 1. Fill in patches/my-feature/definition (Description, Upstream-Status).
# 2. Hack on a scratch copy, then:
git diff > patches/my-feature/0001-what-it-does.patch
rm patches/my-feature/0001-TODO.patch   # remove the stub
# 3. Verify:
scripts/apply-patches.sh --check
```

One patchset = one concern. If it can't be dropped independently, split it.

## Weekly sync (automatic)

`upstream-sync.yml` runs the rebase window only: Fri 15:00 UTC
(Sat 00:00 JST) + on manual dispatch. Window ends Mon 23:59 JST.
Success → `upstream` + `develop` pushed. Nothing to do.
Outside the window: land PRs into `develop`, prune merged
`sync/*`/`conflict/*` branches; do not merge upstream or retarget `.patch`
files. Unfinished window branches are discarded and redone next window.

## Conflict repair (Issue arrives with label `upstream-conflict`)

```bash
git fetch origin
git checkout conflict/<date>-<sha>   # from the Issue
./scripts/apply-patches.sh --check   # reproduces the failure
```

1. Fix the `.patch` hunks in `patches/<failed-name>/` (rebase onto new upstream).
2. If upstream accepted the change upstream, delete the patchset dir +
   its `series.conf` line instead (record the upstream commit in the PR text).
3. `--check` must print `check passed`.
4. Push to the conflict branch, open PR to `develop`. One patchset per commit.
5. CI re-runs the check on the PR.

## Retarget after upstream moves

Run this first, before fixing any patch by hand:

```bash
python scripts/retarget-patches.py --report retarget.md --json retarget.json [--write]
python scripts/tests/test_retarget_patches.py   # self-test on synthetic repos
```

The defaults are `--old-base $(git merge-base HEAD mirror/master)` and
`--new-base mirror/master`. The tool replays the stack twice in temporary
indexes, using only git plumbing (no checkout). The stack must be strict-green
on the old base. On the new base, a patch that fails strict apply is merged
3-way with `git merge-tree`.

- `OK`: the patch applies strictly. Its file is never touched.
- `RETARGETED`: the 3-way merge was clean and the tool regenerated the diff
  body. The header and trailer are kept. `--write` rewrites only these files.
  Review them anyway, because a clean merge does not prove the code is right.
  If the report says the hunks shrank, upstream took part of the change.
  `generated` means the tool reran `tools/make_requests`, which raises
  `SERVER_PROTOCOL_VERSION` by one per patch. A RETARGETED patch is
  `provisional` when it touches files of a skipped patch. The tool does not
  write it unless you pass `--write-provisional`, because its context may
  change once that earlier patch is fixed.
- `ABSORBED`: upstream already contains the whole change. The report gives
  the evidence commit found with `git log -S` and the `# OBSOLETE ...`
  series.conf line to use. Retiring the patch is still a human decision
  (GOVERNANCE R1).
- `CONFLICT` and `BLOCKED-BY:<patch>`: these patches are left for a human or
  AI to fix. A `BLOCKED-BY` patch conflicts in files that an earlier failed
  patch touches. Fix that earlier patch first, then rerun the tool.

Exit codes:

- 0: the gate will pass once the RETARGETED files are written.
- 1: CONFLICT, BLOCKED-BY, ABSORBED or OLD-FAIL patches remain. An ABSORBED
  patch still fails the gate until a human retires it.
- 2: usage or precondition error.
- 3: unexpected internal error.

The tool deletes old `--json` and `--report` files when it starts, and writes
patch files only after every rewrite has been verified.
`scripts/apply-patches.sh --check` is still the gate. The tool applies patches in
byte (C) order. The report has a WARN section that lists patchsets whose order
would differ under a locale-aware glob sort.

## Harvest GE-Proton patch changes

Run this before porting GE patches by hand:

```bash
python scripts/ge-harvest.py --ge-repo ../proton-ge-custom --report harvest.md --json harvest.json [--write]
python scripts/tests/test_ge_harvest.py
```

The defaults are `--ge-new ge/master` (else `upstream/master`),
`--ge-old $(git -C <ge-repo> merge-base HEAD <ge-new>)`, and `--author` from
`git config`. The tool reads the `Ported from GE-Proton <path>` line in every
`definition` to map GE files and directories to patchsets. It then classifies
each `*.patch` that changed under GE `patches/` in that range. It replays
the stack once on the base tree (`HEAD`, or `--patches-ref`) in a temporary
index, and evaluates every item at its own place in the stack.

- `UPDATE-APPLIES`: GE-new applies strictly where the wine-side file sits,
  and the wine-side file equals GE-old. It replaces the file verbatim.
- `UPDATE-MERGED`: the wine-side file differs from GE-old (a local rebase or
  edit). The tool merges the three patch texts with `git merge-file`, with
  ours = the wine-side file, base = GE-old and theirs = GE-new. Hunk line
  numbers and index lines are normalized first. The merged text is applied
  with `--recount`, and the body is regenerated from the trees, keeping the
  wine-side header and trailer. GE-new cannot be built as a tree on this
  stack, so the merge works on patch text, not on trees. Two guards turn a
  merge into `UPDATE-CONFLICT`: a hunk copied unchanged from the wine-side
  file must land on the same line as before (duplicated context would
  otherwise move it), and the line delta from the wine-side tree to the merged
  tree must equal GE's own GE-old to GE-new delta, per file. Review these
  files anyway.
- `UPDATE-CONFLICT`: the report carries the GE delta (GE-old vs GE-new patch
  text) for a hand port. A file GE added that already exists on the wine side
  with other content is always a conflict ("already ported, GE-old unknown"),
  and the delta is then wine-side vs GE-new.
- `NEW-APPLIES` / `NEW-CONFLICT`: a new file inside a mapped GE directory
  goes into that patchset in name order. Only modified and renamed files are
  matched by `Subject:`; an added file is matched by name only. An unmapped
  wine-side file becomes a proposed patchset: `ge-pending-<slug>`,
  `ge-game-<slug>`, `ge-proton-<slug>`, `ge-staging-<dir>` (one patchset per
  wine-staging directory), or `ge-<dir>-<file>` (as for bluetooth-le and
  llvm-libc). Two GE files that map to the same patchset or file name are
  both a "name collision" conflict. A series.conf slot is reused only when it
  is an active entry without a directory or a `# NEEDS-REBASE ...: <name>`
  line, and `--write` uncomments it. A DISABLED, OBSOLETE or other tagged
  line naming the patchset makes the proposal a conflict. Otherwise the
  proposal goes after the last entry of its family, then at the end of the
  series if that fails. New items are tried in GE protonprep order, each on
  top of the ones accepted before it. A file under a GE directory that
  protonprep applies inside the wine tree (`wine-hotfixes`, `game-patches`,
  `proton`, `proton-ds5-haptic`, `ge-video-rework`) is never `PROTON-SIDE`;
  if its targets are missing it is a conflict.
- `REPLACE-CONFLICT`: the GE commit that added this file also deleted another
  file in the same mapped directory. The two are reported together and
  nothing is written, so the old file never stays active next to its
  replacement.
- `NEW-UNUSED`: GE carries the file, but protonprep does not apply it.
- `DELETED-IN-GE`: a retirement candidate, with the GE commit that deleted
  it. Nothing is disabled (R1). Check absorption with `retarget-patches.py`.
- `INACTIVE`: the counterpart is commented out in series.conf or lives under
  `<patchset>/disabled/`. `--write-inactive` copies GE-new verbatim into a
  commented-out patchset, as hand ports did, but only when the wine-side file
  equals GE-old or is new. The gate does not apply it, so this cannot break
  `--check`, but it is not tested either.
- `UNMATCHED`: no wine-side counterpart was found, or GE modified a file that
  was never ported.
- `PROTON-SIDE`: the patch touches paths that are not in the wine tree
  (dxvk, vkd3d-proton, lsteamclient, steam_helper, ...). Report only.
- `UP-TO-DATE` / `IGNORED`: nothing to do.

The final series.conf is built once, and the cumulative check replays exactly
that order (patchsets in series order, files in byte order), so the gate sees
what was validated. If a later patch breaks, the tool demotes the nearest
accepted change that shares files with it, a rename whose old place was
earlier included, and replays again. `--write` touches only the `*-APPLIES`
and `UPDATE-MERGED` results, so `scripts/apply-patches.sh --check` stays
green. `--out-dir DIR` writes the same files under `DIR/patches/` instead.
With the default `--ge-old`, the tool warns when the fork already holds GE
changes newer than that merge-base, which means the GE clone is stale.
Exit codes follow tool 1: 0 = nothing left for a human, 1 = UPDATE-CONFLICT,
NEW-CONFLICT, REPLACE-CONFLICT, UNMATCHED, INACTIVE or DELETED-IN-GE items
remain (the reports are still written), 2 = usage or precondition error,
3 = internal error. Use `--allow-old-fail` for history that was not strict.

## Safety invariants (non-negotiable)

- Never `push --force` on `master`, `develop`, or `upstream`. Conflict
  branches are disposable; shared branches are not.
- Never edit Wine source on `master` or `develop` — fix the `.patch` files.
- Never delete a failing patch to "pass". Fix it or upstream it.
- Verify by running (`--check`, real apply in a scratch worktree), not by reading.
- Small batches: rebase one patchset per commit so bisect keeps working.
- `workflow_dispatch` with `dry_run: true` exists — rehearse workflow
  edits there before they run on schedule.
- Secrets: none needed (public upstream fetch). Never echo tokens in logs.

## Switching upstream to GitLab (when freshness matters)

One line in `upstream-sync.yml` env + dispatch input default:

```
https://gitlab.winehq.org/wine/wine.git
```

Everything else (branches, script, Issue flow) is URL-agnostic.
