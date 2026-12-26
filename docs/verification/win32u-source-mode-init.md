# Initialize local partial-read display modes

Product candidate on clean Wine #59, base
[`6412bf8f4074ee229683e0c9d69ae3b42361cbda`](https://github.com/CaskPort/wine/tree/6412bf8f4074ee229683e0c9d69ae3b42361cbda).
The standalone `win32u-source-mode-init` patchset follows
`ge-wineland-child-rendering`; no media, input, synchronization or
diagnostic workflow changes.

## Evidence and root cause

Wine #29's original comparison is still historically red; explicit flush
controls and later passive durability did not establish natural shutdown.
The subsequent exact old/new sealed run
[51983109215](https://github.com/CaskPort/wine/actions/runs/51983109215),
artifact 17925816381 (4,091,968 bytes,
SHA256 `60cfc9aa8fd0c4f4b221a12c8627f7fcd51ddb799939289b97f1cb44d35c7b5f`),
obtained valid hives but both servers remained alive after session-end.
The successful diagnostic is forced-after-durable REPORT_ONLY, not
natural shutdown nor equivalence.

The independently parsed synthetic raw HKLM exports contain two
`Current` display-mode values under the same GPU, each also visible
through the ControlSet001/CurrentControlSet alias. In the old/new
pair, the binary is 148 bytes and first 116 bytes are identical.
Four exported rows have identical within-lane blobs; each old/new pair
differs in exactly 14 bytes, all at offsets 116--147:
116,122,123,124,129,130,131,132,138,139,140,145,146,147.
The GPU identity is independently linked by the unchanged PCI instance
and VideoID references. Do not classify these bytes as harmless
timestamps, or infer a particular stack value or private-content leak
from synthetic evidence.

In `dlls/win32u/sysparams.c`, `read_source_mode` copies from
`dmFields` only up to (excluding) `dmICMMethod`, while
`write_source_mode` serializes from `dmFields` through the full
DEVMODEW. In the exact header DEVMODEW is 220 bytes, dmFields is at72
and dmICMMethod at188: hence 116 initialized bytes vs 148 serialized.
`add_modes` originally declares the local `virtual` and
`registry_mode` without initialization. Successful reads into those
locals can subsequently be written via the single-output virtual mode,
Gamescope mode, or Registry position-update routes. Therefore merely
copying the stored display fields leaves the remaining bytes and
header of those local records unspecified. This is a source-backed
initialization defect consistent with the observed tail, not proof
which individual runtime invocation produced the raw historical value.

Initialize just these two fallback locals, with the existing DEVMODEW
size convention; leave the read/write routines unchanged. Full initialized
host modes and all 148 bytes provided by direct serialization still
behave as before. No registry-wide normalization, change of serialized
size, changes to active display mode policy, or claim of resolving
historical server SIGSEGV/shutdown.

## Verification

Run `python3 scripts/tests/test-source-mode.py <applied-tree>` after
cumulative series application. The test extracts the real DEVMODEW typedef
and actual `add_modes`, `read_source_mode`, `write_source_mode`,
`sync_mode_position` and `is_detached_mode` bodies. A bounded synthetic
registry and simple mode-list controls isolate serialization. GCC
`-ftrivial-auto-var-init=pattern` deliberately makes old uninitialized
stack fields reproducible; it is an extracted C contract test, not a
Wine runtime claim. Baseline with `--baseline` must fail exactly the
three partial-read tail assertions; all seven independent display-field,
fallback and complete-mode controls must pass. Candidate 10/10 passed.
Full strict cumulative `--check` and real apply of exact clean #59
archive both passed 107 patchsets/650 files (prior 106/649). Applied
candidate sysparams.c SHA256
`52aab722eb4bf8bf730f7a0d4e9b657f1a5b4d7571675ca2c100305ba51e1ec9`;
baseline applied source SHA256
`a057fd177e1a8380c576ab9265681372ab8ef36ddba619bcf774240ddbfa2389`.
No clean full build or runtime of this candidate has been performed.

For later hosted runtime verification use an exact normal build of this
candidate and a known baseline archive; synthetic Xvfb same topology,
fresh isolated prefix, actual Wine registry query of Current/Registry
after deliberate repeated display topology refresh and one ordinary
mode transition. Require Wine-reported identity/position/resolution
and same expected display values, verify selected successful partial-read
route (not merely a cold initialization), inspect raw size and actual
serialized tail for only that route, and keep normal fully populated
mode control. Record raw values in exact separate receipts; wait for
actual durable hives before any cleanup, and do not count forced
cleanup as natural shutdown. Existing old/new unrelated binary and
registry differences remain report-only.
