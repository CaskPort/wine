# A1: report-only patch text audit

This is a cheap advisory review aid for #29, not a proof of fidelity, a runtime
test, or a replacement for the cumulative apply check. It does not apply a
patch, run Wine, read an upstream origin, or modify the work tree. Python 3
standard library only; the normal patch-apply path adds no dependency.

From a Wine checkout:

```sh
python3 scripts/tests/test_deletion_audit.py
python3 scripts/deletion-audit.py --output "$RUNNER_TEMP/deletion-audit.json"
```

Use `--root /path/to/wine` to read a different pinned checkout. The tool scans
enabled top-level `*.patch` files in series order and C-family textual hunks
in each file. JSON is deterministic; source lines and patch lines are one-based.
`function_hint` is only the function token from the hunk heading, if present.
Coverage counts all textual hunks and audited C-family hunks separately.
`opaque_markers` counts encountered binary/rename/copy/file-mode markers; it
is not a count of skipped files, and a file containing such a marker can still
have auditable text. Findings exit zero. Exit 2 with a nonempty `errors`
array means incomplete input/parser coverage, not a finding threshold. Upload
the report even on exit 2. Keep the existing cumulative patch apply
check as its own separate CI gate.

Rules:

- **unpaired-deletion:** token-based store, call, guard, or branch deletion
  without the same signature among added rows of the same hunk, with
  occurrence-counted pairing. Changed conditions remain visible. A lexical
  match can hide changed call arguments or value assignments; an unmatched
  site may simply have moved to a different hunk.
- **added-exit:** inventory of added `return`, `goto`, `break`, `continue`,
  including inline guarded returns and a small set of named stub statuses.
  Ordinary terminal and early returns are not generally distinguishable in a
  patch alone. Do not use the count as a failure threshold.
- **overlay-hardware-input-drop:** targeted warning for a new
  `steam_overlay_suppresses_hardware_input` guard followed immediately by
  a success return inside the `server_send_hardware_message` hunk in
  `dlls/win32u/message.c`. This does not infer ownership or detect all
  equivalent custom wrappers.

This is not a C parser; multi-line guards, raw strings, indirection, or
function-context gaps can produce misses and false positives. Keep report-only
until review establishes precision. Full JSON is suitable as a CI artifact;
prefer publishing only counts and narrowly selected findings in CI summaries.
When comparing the historic corpus from commit `93257c3`, optionally run
`CASKPORT_WINE_ROOT=/path/to/93257c3 python3 scripts/tests/test_deletion_audit.py`
to verify the exact ckey and 0007 hits. Do not set that environment variable
for unpinned future CI runs.
