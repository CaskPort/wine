# Fresh-prefix evidence audit (M2 / #29)

This is an offline comparison of existing disposable, explicitly flushed prefix
snapshots. It does not read a user's prefix, launch Wine, unpack prefix filesystem
contents, or rebuild/download an install. Normal capture must use the same fresh
prefix, PE32/PE64 probes, registry export commands and a successful explicit
`RegFlushKey` for HKLM, HKCU and HKEY_USERS\.Default **before** shutdown and
snapshot. All three raw hives must be regular files after that flush and after
normal wineserver wait; no missing hive is an empty registry. The observed raw
hives and reg exports are parsed independently and compared to the saved snapshot;
hive file sizes and hashes must also match the inventory.

Capture in a disposable, network-isolated runner, outside any evidence upload
root. Never upload an install, prefix, HOME directory or symlink. The evidence
artifact contains only the sealed bounded allowlisted ZIP from capture. Supply
the independently verified outer artifact digest and size (not a trust claim
from inside the ZIP), and the exact two original source artifact IDs in order:

```sh
python3 scripts/compare-prefix.py --artifact evidence.zip \
  --sha256 OUTER_SHA256 --bytes OUTER_SIZE \
  --source-artifacts BASELINE_ID CANDIDATE_ID --output prefix-comparison.json
```

The primary normal capture lane names are old/new. The explicit opt-in
`--historical-flush-controls` compares old-flush-control/new-flush-control in
historical diagnostic evidence while requiring failed unflushed old/new statuses.
This never converts the original red route to green. Exit 0 means the selected
explicitly flushed comparison completed, not that its changes are harmless.
Exit 2 means incomplete or invalid evidence. Only serialized Wine key
timestamps and the separate file mtime view are normalized; registry values,
file data, type, mode and link target differences remain reportable. The report
includes original lane statuses, exact digest, and source artifact metadata.
It establishes neither runtime equivalence nor an unmodified upstream baseline.

The normal PR workflow tests synthetic archive/evidence fixtures only.

## Direct evidence

[Diagnostic run 51638564123](https://github.com/CaskPort/wine/actions/runs/51638564123)
used two sealed Wine #68 overlay packages. Both original fresh-prefix cases
booted PE32/64 and exported registry data; all three raw hives were still absent
before and after the identical forced shutdown and normal server wait. Both
independent fresh explicit-flush controls had all three hives present immediately
after successful RegFlushKey and after the same shutdown. The artifact was
verified, every raw hive/export independently reparsed, and the existing
snapshots compared offline: HKLM export 93 changed keys, system.reg 18;
HKCU, HKU-default, user.reg and userdef.reg zero changed keys; 1530 file
differences (including the 3 raw hives), 483 mtime-only differences.
This is evidence for the explicit-flush capture contract, not proof of the
root cause of the original missing hives. No rerun was required.
