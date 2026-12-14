#!/usr/bin/env python3
"""Report-only census over A4 four-way verdicts (Issue #31 A4).

Reads the verdict TSV produced by ``scripts/ci/verdict.py`` (whose rows
already follow the prefix order of ``series.conf``) and the per-prefix
candidate effects ``E_i`` produced by ``scripts/ci/prefix-delta.py``,
then writes:

* ``census.tsv`` -- one row per prefix with the design-memo columns
  (``patchset/prefix_index/origin_sha/verdict/verdict_sublabel/``
  ``functions_changed/functions_drift/omission/relocated/evidence_ref``)
* ``summary.json`` -- four-way counts and ratios, both denominators,
  base/series state key, VERIFIED/UNVERIFIED status, provisional
  ADAPTED notes, and the ~20% triage guidance (display only).

Population and denominators (design memo, section 6):

* denominator 1 (patchsets): effective ``series.conf`` entries only.
  Comment lines, blank lines and NEEDS-REBASE entries are OUTSIDE the
  population and are named as such. Never mixed with denominator 2.
* denominator 2 (files): ``*.patch`` files under ``patches/<name>/``
  for the effective patchsets.
* ``unpairable-conflicted`` rows are KEPT in the denominator (an
  ``unverdictable`` column states the fact; exclusion would inflate).

Function counting (provisional -- the Issue leaves the method open, so
this implementation picks the simplest stdlib heuristic and records
that choice in the output):

* unit: distinct ``(file, function)`` pairs per patchset, parsed from
  the normalized candidate ``E_i``. Multiple hunks touching the same
  function count once (in-patchset dedup). Re-touches across prefixes
  count per prefix AND collapse into a cumulative unique total keyed
  by (file, function) alone (both reported). *
* function name: the ``@@ ... @@ <func>`` hunk trailer when present,
  else ``(file-scope)``. Only C-family files (``.c/.h/.cpp/.hpp/.cc``)
  yield function pairs; every other path lands in the ``non_c_files``
  bucket and is counted separately, never as a function.
* ``functions_drift``: for ``drift-only`` rows equals
  ``functions_changed`` (every change is adaptation-covered by
  definition); otherwise 0. Documented, not derived.

State management (design memo, section 7 -- this-time scope):

* state key = ``base_sha + series_sha`` (series.conf content sha256).
  ``--expected-state`` carries the previous key; any change (or a
  missing file) marks the whole census ``UNVERIFIED`` automatically.
  Output is still written; the status lives in ``summary.json``.
* ADAPTED TAG format / expiry default / 30% denominator are UNDECIDED
  in the Issue, so this census uses provisional shapes and records them:
  ``adaptations`` entries MAY carry ``tag``/``expires`` (YYYY-MM-DD).
  An expired tag demotes that row from ``drift-only`` to ``diverged``
  (sublabel ``adapted-expired``, default-deny on stale cover). A global
  drift share above ``--adapted-limit`` (default 0.30, drift functions
  over all changed functions -- denominator choice is provisional and
  recorded) demotes every ``drift-only`` row to ``diverged`` (sublabel
  ``adapted-over-limit``). Both are REPORT-ONLY verdict notes: they
  never affect the exit code and never gate anything -- enforcement
  gating is explicitly out of scope for the first census.

Report-only contract: exit code 0 whenever the census artifacts are
written, regardless of the diverged share. Non-zero exits happen only
on I/O or internal errors. The gate workflow MUST use
``continue-on-error: true`` so census results can never flip the
existing ``--check`` verdict.
"""
import argparse
import datetime
import json
import sys
from pathlib import Path

C_FAMILY = (".c", ".h", ".cpp", ".hpp", ".cc")

TSV_COLUMNS = (
    "patchset",
    "prefix_index",
    "origin_sha",
    "verdict",
    "verdict_sublabel",
    "functions_changed",
    "functions_drift",
    "omission",
    "relocated",
    "evidence_ref",
)

VERDICTS = ("clean", "drift-only", "diverged", "unpairable-conflicted")


def _import_prefix_delta():
    from importlib.util import module_from_spec, spec_from_file_location
    path = Path(__file__).resolve().parent / "prefix-delta.py"
    spec = spec_from_file_location("prefix_delta", path)
    assert spec is not None and spec.loader is not None
    mod = module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


_PD = None


def _pd():
    global _PD
    if _PD is None:
        _PD = _import_prefix_delta()
    return _PD


def _strip_diff_path(token):
    token = token.split("\t", 1)[0].rstrip()
    if token in ("/dev/null", ""):
        return token
    for prefix in ("a/", "b/"):
        if token.startswith(prefix):
            return token[len(prefix):]
    return token


def parse_hunk_functions(diff_text):
    """Return (function_pairs, non_c_files) from a unified diff.

    ``function_pairs`` is a set of ``(path, function)`` with C-family
    files only. ``non_c_files`` is a set of touched non-C paths.
    """
    pairs = set()
    non_c = set()
    cur_path = None
    for raw in (diff_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw.startswith("diff --git "):
            parts = raw.split(" ")
            cur_path = _strip_diff_path(parts[2]) if len(parts) >= 4 else None
        elif raw.startswith("@@"):
            func = raw.split("@@")[-1].strip() or "(file-scope)"
            if cur_path is None:
                continue
            if cur_path.endswith(C_FAMILY):
                pairs.add((cur_path, func))
            else:
                non_c.add(cur_path)
    return pairs, non_c


def read_verdict_tsv(path):
    rows = []
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    if not lines:
        return rows
    header = lines[0].split("\t")
    for line in lines[1:]:
        if not line.strip():
            continue
        cells = line.split("\t")
        rows.append({k: cells[i] if i < len(cells) else "" for i, k in enumerate(header)})
    return rows


def _is_expired(expires, today):
    try:
        return datetime.date.fromisoformat(expires) < today
    except (ValueError, TypeError):
        return False


def build_census(verdict_rows, effects, adaptations, base_sha, series_sha,
                 patch_file_total, today=None, adapted_limit=0.30):
    """Aggregate verdict rows + effects into census rows and a summary."""
    today = today or datetime.date.today()
    rows = []
    cumulative = set()
    counts = {v: 0 for v in VERDICTS}
    drift_funcs = 0
    changed_funcs = 0
    non_c_total = 0
    expired_names = set()

    for name, entry in (adaptations or {}).items():
        exp = entry.get("expires") if isinstance(entry, dict) else None
        if exp and _is_expired(exp, today):
            expired_names.add(name)

    # First pass: per-row function counts from the candidate E_i.
    staged = []
    for r in verdict_rows:
        name = r.get("patchset", "")
        pairs, non_c = parse_hunk_functions(effects.get(name, ""))
        cumulative |= {(f, fn) for (f, fn) in pairs}
        staged.append((r, name, pairs, non_c))
        changed_funcs += len(pairs)
        non_c_total += len(non_c)

    for r, name, pairs, _non_c in staged:
        n_changed = len(pairs)
        verdict = r.get("verdict", "")
        sublabel = r.get("verdict_sublabel", r.get("sublabel", ""))
        n_drift = n_changed if verdict == "drift-only" else 0
        drift_funcs += n_drift
        rows.append({
            "patchset": name,
            "prefix_index": r.get("prefix_index", ""),
            "origin_sha": r.get("origin_sha", "unknown"),
            "verdict": verdict,
            "verdict_sublabel": sublabel,
            "functions_changed": n_changed,
            "functions_drift": n_drift,
            "omission": r.get("omission", "false"),
            "relocated": r.get("relocated", "false"),
            "evidence_ref": r.get("evidence_ref", ""),
            "_stale_cover": bool(verdict == "drift-only" and name in expired_names),
        })

    drift_share_pre = (drift_funcs / changed_funcs) if changed_funcs else 0.0
    over_limit = bool(drift_share_pre > adapted_limit)

    adapted_expired = []
    for row in rows:
        if row.pop("_stale_cover"):
            row["verdict"] = "diverged"
            row["verdict_sublabel"] = "adapted-expired"
            row["functions_drift"] = 0
            adapted_expired.append({
                "patchset": row["patchset"],
                "tag": (adaptations or {}).get(row["patchset"], {}).get("tag", ""),
                "expires": (adaptations or {}).get(row["patchset"], {}).get("expires", ""),
            })
        elif over_limit and row["verdict"] == "drift-only":
            row["verdict"] = "diverged"
            row["verdict_sublabel"] = "adapted-over-limit"
            row["functions_drift"] = 0
    if over_limit:
        drift_funcs = 0
        for row in rows:
            if row["verdict"] == "drift-only":
                drift_funcs += row["functions_changed"]
    for row in rows:
        if row["verdict"] in counts:
            counts[row["verdict"]] += 1

    total = len(rows)
    ratios = {v: (counts[v] / total if total else 0.0) for v in VERDICTS}
    drift_share = (drift_funcs / changed_funcs) if changed_funcs else 0.0
    diverged_changed = sum(row["functions_changed"] for row in rows
                           if row["verdict"] == "diverged")
    diverged_share = (diverged_changed / changed_funcs) if changed_funcs else 0.0
    if counts["clean"] + counts["drift-only"] + counts["diverged"] == 0:
        guidance = ("no paired verdicts (all rows unpairable-conflicted): "
                    "triage guidance is not applicable until origin pairing "
                    "exists (material only, no action taken).")
    elif diverged_share < 0.20:
        guidance = ("diverged is below ~20% of changed functions: "
                    "in-place adaptation is the candidate path "
                    "(material only, no action taken).")
    elif diverged_share < 0.60:
        guidance = ("diverged reaches ~20% or more of changed functions: "
                    "verify-in-the-loop re-porting is the candidate path "
                    "(material only, no action taken).")
    else:
        guidance = ("divergence is large: exclusion of the series from "
                    "the overlay is the candidate for consideration "
                    "(material only, no action taken).")

    summary = {
        "base_sha": base_sha,
        "series_sha": series_sha,
        "population": {
            "patchsets": total,
            "patch_files": patch_file_total,
            "note": ("denominator 1 = effective series.conf patchsets; "
                     "denominator 2 = *.patch files under them; "
                     "comment/NEEDS-REBASE lines are outside the population; "
                     "unpairable-conflicted rows are KEPT in the denominator."),
        },
        "counts": counts,
        "total": total,
        "ratios": ratios,
        "functions": {
            "changed_total": changed_funcs,
            "drift_total": drift_funcs,
            "drift_share": drift_share,
            "diverged_changed": diverged_changed,
            "diverged_share_of_changed": diverged_share,
            "cumulative_unique": len(cumulative),
            "non_c_files_touched": non_c_total,
            "method": ("provisional stdlib heuristic: (file,function) from "
                       "@@ trailers, (file-scope) fallback, C-family only; "
                       "non-C counted separately. Issue-undecided."),
        },
        "unverdictable_kept_in_denominator": True,
        "adapted_expired": adapted_expired,
        "adapted_limit": adapted_limit,
        "adapted_limit_denominator": ("provisional: drift functions over all "
                                      "changed functions (global). The Issue "
                                      "leaves patchset-local vs global open."),
        "adapted_over_limit": over_limit,
        "adapted_note": ("TAG/expiry/30% shapes are provisional (Issue-open); "
                         "demotions are report-only verdict notes, never gate "
                         "enforcement."),
        "triage_guidance": guidance,
        "guidance_note": ("display only; no re-port, no series exclusion, "
                          "no forced gating is performed by this census."),
    }
    return rows, summary


def render_tsv(rows):
    lines = ["\t".join(TSV_COLUMNS)]
    for r in rows:
        lines.append("\t".join([
            str(r.get("patchset", "")),
            str(r.get("prefix_index", "")),
            str(r.get("origin_sha", "unknown")),
            str(r.get("verdict", "")),
            str(r.get("verdict_sublabel", "")),
            str(r.get("functions_changed", 0)),
            str(r.get("functions_drift", 0)),
            str(r.get("omission", "false")),
            str(r.get("relocated", "false")),
            str(r.get("evidence_ref", "")),
        ]))
    return "\n".join(lines) + "\n"


def check_state(expected_path, base_sha, series_sha):
    """Return (status, expected_key, actual_key). Missing/change=UNVERIFIED."""
    actual = {"base_sha": base_sha, "series_sha": series_sha}
    if not expected_path:
        return "UNVERIFIED", None, actual
    try:
        expected = json.loads(Path(expected_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "UNVERIFIED", None, actual
    if (expected.get("base_sha") == base_sha
            and expected.get("series_sha") == series_sha):
        return "VERIFIED", expected, actual
    return "UNVERIFIED", expected, actual


def count_patch_files(patches_dir, order):
    total = 0
    per = {}
    base = Path(patches_dir)
    for name in order:
        files = sorted((base / name).glob("*.patch")) if (base / name).is_dir() else []
        per[name] = len(files)
        total += len(files)
    return total, per


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--verdict-tsv", required=True)
    ap.add_argument("--effects-dir", required=True)
    ap.add_argument("--series", required=True)
    ap.add_argument("--patches-dir", required=True)
    ap.add_argument("--base-sha", default="")
    ap.add_argument("--adaptations", default=None)
    ap.add_argument("--expected-state", default=None)
    ap.add_argument("--today", default=None,
                    help="YYYY-MM-DD override for expiry checks (tests)")
    ap.add_argument("--adapted-limit", type=float, default=0.30,
                    help="drift-share cap; over-limit demotes drift-only "
                         "to diverged (report-only note)")
    ap.add_argument("--out-tsv", required=True)
    ap.add_argument("--out-summary", required=True)
    ap.add_argument("--out-state", default=None,
                    help="write the actual state key JSON here")
    args = ap.parse_args(argv)

    pd = _pd()
    series_text = Path(args.series).read_text(encoding="utf-8")
    order = pd.resolve_series(series_text)
    series_sha = pd.series_sha(series_text)
    patch_file_total, _per = count_patch_files(args.patches_dir, order)

    verdict_rows = read_verdict_tsv(args.verdict_tsv)
    effects = {}
    for name in order:
        idx = next((r.get("prefix_index", "") for r in verdict_rows
                    if r.get("patchset") == name), None)
        cand = None
        if idx:
            matches = sorted(Path(args.effects_dir).glob(f"prefix-{int(idx):04d}-{name}.delta"))
            cand = matches[0] if matches else None
        else:
            matches = sorted(Path(args.effects_dir).glob(f"prefix-*-{name}.delta"))
            cand = matches[0] if matches else None
        effects[name] = cand.read_text(encoding="utf-8") if cand else ""

    adapt_map = {}
    if args.adaptations:
        adapt_map = json.loads(Path(args.adaptations).read_text(encoding="utf-8"))
    today = datetime.date.fromisoformat(args.today) if args.today else None

    rows, summary = build_census(verdict_rows, effects, adapt_map,
                                 args.base_sha, series_sha,
                                 patch_file_total, today=today,
                                 adapted_limit=args.adapted_limit)
    status, expected, actual = check_state(args.expected_state,
                                           args.base_sha, series_sha)
    summary["state"] = status
    summary["state_note"] = ("key = base_sha + series_sha; any change (or a "
                             "missing expected file) marks the census "
                             "UNVERIFIED automatically.")

    Path(args.out_tsv).write_text(render_tsv(rows), encoding="utf-8", newline="\n")
    Path(args.out_summary).write_text(json.dumps(summary, indent=2) + "\n",
                                      encoding="utf-8", newline="\n")
    if args.out_state:
        Path(args.out_state).write_text(json.dumps(actual, indent=2) + "\n",
                                        encoding="utf-8", newline="\n")
    print(f"census: {len(rows)} prefixes, state={status}")
    print(f"counts: {json.dumps(summary['counts'])} "
          f"patch_files={patch_file_total} "
          f"functions_changed={summary['functions']['changed_total']}")
    # Report-only: exit 0 whenever artifacts are written.
    return 0


if __name__ == "__main__":
    sys.exit(main())
