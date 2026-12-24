# WOW64 install manifest and PE export audit (M2 / #29)

Build-free comparison of two **already built, independently verified** WOW64 package ZIPs.
This does not initiate another Wine build, unpack/expose package contents, run Wine, or
download an artifact. It compares install file paths, types, modes, link targets, file
content hashes, and named and ordinal DLL exports (including forwarders). It reports
all differences; it does not infer whether a change is intentional. Fresh-prefix,
registry, actual runtime and DLL import checks are separate work.

## Local or shared-artifact verification

Use the canonical `wow64-candidate-…` ZIPs, and supply exact immutable pins obtained
from independently verified producer metadata and archive bytes:

```sh
python3 scripts/compare-install.py --pins pins.json \
  --baseline baseline.zip --candidate candidate.zip --output manifest-report.json
```

`pins.json` has precisely these fields, with no URLs or expiration dates:

- `schema`: integer 1
- `baseline` and `candidate`: identical field schemas, each containing:
  - `source_sha`, `patch_tree_sha`: 40 lowercase hexadecimal digits
  - `source_ref`: exact branch ref or PR merge ref; `repository`: CaskPort/wine
  - `workflow`: repository/workflow path@source_ref; `run_id` and `run_attempt`: positive integers
  - `series_sha256`, `outer_sha256` (ZIP), `inner_sha256` (tar.zst): 64 lowercase hexadecimal digits
  - `outer_bytes`, `inner_bytes`: exact positive sizes within package bounds
  - `runtime_gate`: not_run, as in the package manifest (no runtime claim)

A pin document is caller-provided trust material, not an authentication mechanism.
The script compares every BUILD-INFO field and SHA256SUMS, exact ZIP size and digest,
exact compressed inner size and digest, and safely scans tar members without extracting
files. It rejects duplicate or unsafe paths, invalid links, malformed PE data, wrong
PE bitness in architecture directories, incomplete scans, or invalid pin schema.
There is no live GitHub metadata or artifact expiry dependency; retain the verified
pins and ZIPs before artifacts expire.

Exit 0 means comparison completed, even when differences exist (report-only).
Exit 2 means incomplete/invalid input; it is not a clean result. The JSON includes
both complete supplied pin records, coverage counts, differences and any error.
File content differences are not ABI or runtime differences. The PE scan compares
ordinal/name/forwarder identities, not executable code or import behavior.

The normal PR workflow runs only synthetic small archive/PE mutation fixtures; it
does not fetch historical artifacts, trigger a build, or claim product runtime.

## Previously verified diagnostic

[Run 51636001054](https://github.com/CaskPort/wine/actions/runs/51636001054)
compared exact earlier official package ZIPs from runs 51321214284 and 51620870350
(PR #68 merge sources `4656c10125e51322945ac11eee74bf42f91806e8` and
`1740d11f327c11dff2903c248b013329de36362e`).
Both contained 4231 paths, 1228 DLLs and 163367 exported ordinals;
there were zero added/removed paths, mode/type/link or export identity differences,
and 1582 content changes. A local replay using the reusable CLI and the exact same
sealed archives reproduced that complete report. This is not evidence for the
unrelated sync-base product or this PR's runtime.
