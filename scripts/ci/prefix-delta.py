#!/usr/bin/env python3
"""Prefix cumulative delta calculator (Issue #31 A4).

Computes, in series.conf order, the in-situ effect of each prefix::

    E_i = diff(C_{i-1}, C_i)

where C_0 is the base tree and C_i is the tree with patchsets
P_1..P_i applied (strict ``git apply``, same backend as
scripts/apply-patches.sh). The verdict input is ALWAYS E_i.
Using a single patch's own diff text as a verdict input is prohibited:
stacking effects (a predecessor deleting lines the patch was authored
against, SDL-order style disappearances) make the single-patch delta
differ from what actually landed in the tree.

Delta-hash scope (cache key + sync-invariance check ONLY)::

    sha256(base_sha + "\\n" + series_sha + "\\n" + prefix_index + "\\n"
           + normalized E_i)

It MUST NOT be used for authentication or provenance decisions.
See the module docstring of verdict.py for the same rule on the
consuming side.

This module is dependency-free (stdlib only) and never touches the
Wine tree: replay happens on a caller-supplied shadow directory.
"""
import argparse
import difflib
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def resolve_series(text, excludes=()):
    """Resolve series.conf content to an ordered patchset list.

    Mirrors scripts/apply-patches.sh: strip '#' comments, remove ALL
    whitespace, skip empty lines. Order is preserved exactly.
    """
    excluded = set(excludes or ())
    order = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0]
        line = "".join(line.split())
        if not line:
            continue
        if line in excluded:
            continue
        order.append(line)
    return order


def series_sha(text):
    """State key component: sha256 over the raw series.conf bytes."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _strip_path(token):
    token = token.split("\t", 1)[0].rstrip()
    if token in ("/dev/null", ""):
        return token
    for prefix in ("a/", "b/"):
        if token.startswith(prefix):
            return token[len(prefix):]
    return token


def normalize_diff(text):
    """Normalize a unified diff for comparison.

    Rules (design memo section 3, both legs share them):
    LF endings, ``a/``/``b/`` prefixes stripped, hunk header line
    numbers dropped, trailing whitespace removed. Comparison inputs
    are the +/- edit lines; context lines and offsets are ignored for
    equality (position moves are reported via ``relocated`` on the
    verdict side, not here).
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    out = []
    for line in text.split("\n"):
        if line.startswith("diff --git "):
            parts = line.split(" ")
            out.append(" ".join(
                _strip_path(p) if p.startswith(("a/", "b/")) else p
                for p in parts
            ))
        elif line.startswith("--- ") or line.startswith("+++ "):
            out.append(line[:4] + _strip_path(line[4:]))
        elif line.startswith("@@"):
            continue
        elif line.startswith("index "):
            continue
        elif line.startswith("\\ "):
            continue
        else:
            out.append(line.rstrip())
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out) + ("\n" if out else "")


def edit_lines(diff_text):
    """Return (removed, added) normalized edit lines as sorted lists.

    Only ``-``/``+`` lines count; ``---``/``+++`` headers, context
    lines, and ``\\ No newline`` markers are excluded. Sorted output
    makes equality order-insensitive by construction (multiset kept).
    """
    removed, added = [], []
    for line in normalize_diff(diff_text).split("\n"):
        if line.startswith("--- ") or line.startswith("+++ "):
            continue
        if line.startswith("-") and len(line) > 0:
            removed.append(line)
        elif line.startswith("+") and len(line) > 0:
            added.append(line)
    return (sorted(removed), sorted(added))


def effects_equal(a_text, b_text):
    """True when two diffs carry the same normalized edit lines."""
    return edit_lines(a_text) == edit_lines(b_text)


def in_situ_effect(before_text, after_text, path="file"):
    """Build E_i for one file: unified diff of C_{i-1} -> C_i text."""
    before = before_text.splitlines(keepends=True)
    after = after_text.splitlines(keepends=True)
    return "".join(difflib.unified_diff(
        before, after,
        fromfile="a/" + path, tofile="b/" + path,
    ))


def effect_from_single_patch(patch_text):
    """Refuse to derive a verdict input from a single patch file.

    Always raises: the verdict path must consume E_i, never the raw
    per-patch diff text. Callers needing E_i from texts use
    :func:`in_situ_effect`; callers needing E_i from a tree use
    :func:`compute_prefix_effects`.
    """
    raise ValueError(
        "single-patch deltas are prohibited as verdict input "
        "(design memo section 2): compute E_i = diff(C_{i-1}, C_i) "
        "via in_situ_effect() or compute_prefix_effects() instead."
    )


def delta_hash(base_sha, series_sha_value, prefix_index, normalized_effect):
    """sha256 cache/invariance key. NOT authentication (see docstring)."""
    h = hashlib.sha256()
    h.update(f"{base_sha}\n{series_sha_value}\n{prefix_index}\n".encode("utf-8"))
    h.update(normalized_effect.encode("utf-8"))
    return h.hexdigest()


def parse_paths(patch_text):
    """Canonical target paths from patch headers (rename not followed)."""
    paths = []
    for line in patch_text.splitlines():
        if line.startswith("diff --git "):
            parts = line.split(" ")
            if len(parts) >= 4:
                paths.append(_strip_path(parts[2]))
        elif line.startswith("--- "):
            p = _strip_path(line[4:])
            if p and p != "/dev/null" and not paths:
                paths.append(p)
    return paths


def _run_git(args, cwd):
    p = subprocess.run(
        ["git"] + args, cwd=str(cwd),
        capture_output=True, text=True,
    )
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout


def compute_prefix_effects(base_tree, patches_dir, order, excludes=()):
    """Apply patchsets in series order on a shadow repo; return E_i list.

    Each entry: {"prefix_index", "patchset", "effect", "applied"}.
    ``applied`` False means the prefix did not apply (verdict side
    maps this to unpairable `does-not-apply`; no semantic check runs).
    The base tree is never modified; the shadow is a fresh temp dir.
    Strict ``git apply`` only (same backend as apply-patches.sh).
    """
    order = [p for p in order if p not in set(excludes or ())]
    shadow = Path(tempfile.mkdtemp(prefix="prefix-delta-"))
    try:
        return _replay(shadow, Path(base_tree), Path(patches_dir), order)
    finally:
        shutil.rmtree(shadow, ignore_errors=True)


def _replay(shadow, base_tree, patches_dir, order):
    for dirpath, dirnames, filenames in os.walk(base_tree):
        if ".git" in dirnames:
            dirnames.remove(".git")
        rel = os.path.relpath(dirpath, base_tree)
        dest = shadow if rel == "." else shadow / rel
        dest.mkdir(parents=True, exist_ok=True)
        for fn in filenames:
            src = Path(dirpath) / fn
            if src.is_symlink():
                continue
            shutil.copy2(src, dest / fn)
    _run_git(["init", "-q"], shadow)
    _run_git(["add", "-A"], shadow)
    _run_git(["-c", "user.email=t@t", "-c", "user.name=t",
              "commit", "-qm", "C_0"], shadow)
    results = []
    for idx, name in enumerate(order, start=1):
        ps_dir = patches_dir / name
        patch_files = sorted(ps_dir.glob("*.patch")) if ps_dir.is_dir() else []
        applied = bool(patch_files)
        for pf in patch_files:
            p = subprocess.run(
                ["git", "apply", "-p1", "--whitespace=fix", str(pf)],
                cwd=str(shadow), capture_output=True, text=True,
            )
            if p.returncode != 0:
                applied = False
                break
        if applied:
            effect = _run_git(["diff", "HEAD", "--"], shadow)
            _run_git(["add", "-A"], shadow)
            _run_git(["-c", "user.email=t@t", "-c", "user.name=t",
                      "commit", "-qm", f"C_{idx} {name}"], shadow)
        else:
            effect = ""
        results.append({
            "prefix_index": idx,
            "patchset": name,
            "effect": effect,
            "applied": applied,
        })
    return results


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--series", required=True, help="path to series.conf")
    ap.add_argument("--tree", required=True, help="base tree directory")
    ap.add_argument("--patches-dir", required=True)
    ap.add_argument("--base-sha", required=True)
    ap.add_argument("--out-dir", default=".golden",
                    help="output dir for prefix effects + manifest")
    ap.add_argument("-W", "--exclude", action="append", default=[],
                    help="exclude patchset (repeatable)")
    args = ap.parse_args(argv)

    series_text = Path(args.series).read_text(encoding="utf-8")
    order = resolve_series(series_text, excludes=args.exclude)
    ssha = series_sha(series_text)
    effects = compute_prefix_effects(args.tree, args.patches_dir, order)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for e in effects:
        norm = normalize_diff(e["effect"])
        dh = delta_hash(args.base_sha, ssha, e["prefix_index"], norm)
        fname = f"prefix-{e['prefix_index']:04d}-{e['patchset']}.delta"
        (out / fname).write_text(e["effect"], encoding="utf-8", newline="\n")
        entries.append({
            "prefix_index": e["prefix_index"],
            "patchset": e["patchset"],
            "applied": e["applied"],
            "delta_hash": dh,
            "effect_file": fname,
        })
    manifest = {"base_sha": args.base_sha, "series_sha": ssha,
                "entries": entries}
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(entries)} prefix effects to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
