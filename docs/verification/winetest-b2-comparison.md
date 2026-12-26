# Wine #30 B2: JUnit comparison component (source-only)

This comparator is deliberately **not** a baseline producer or a verified B2 gate.
No pristine or GE reports have been generated, no nightly has run, no real Wine
test has been counted as passing, and no branch protection or release is changed.
Return 0 means the two supplied reports contain no newly observed failure
signatures, not that their provenance or the product is verified.

Source: CaskPort/wine sync #59 head 6412bf8f4074ee229683e0c9d69ae3b42361cbda,
`programs/winetest/main.c` report_test_done(), test_filtered_out(),
`include/wine/test.h` run_test(), and listed test modules' Makefile.in and
START_TEST definitions. Upstream JUnit reports group by `module:START_TEST`;
individual static C test function names are not exported by JUnit. Never call
these internal function-level identities. The key is stable per START_TEST;
within a key, exact assertion message and source filename are retained
(stripping only the source line number) and compared as a multiset. An additional
identical failure or changed message is red, even in an already-red suite.
Different dynamic values may conservatively require review rather than masking
a new failure. Newly passing whole suites and unexpected todo successes are
reported separately. Todo successes are emitted as failures by winetest.

The source's aggregation counts assertions excluding skips in test.h but
subtracts skips from the successful bucket in report_test_done. Thus assertion
arithmetic is checked on zero-skip suites only; *any* reported or declared skip
is incomplete, as are missing suites, zero assertions, timeout, status,
overflow, inconsistent counts, reduced candidate/reference assertion coverage and malformed reports. No GE result can suppress
a baseline regression. GE missing is explicit, not a passing reference.

## Required separately before B2 gate wiring

- A dedicated pristine upstream source producer with immutable WineHQ source
  SHA, source tree identity/clean checkout, no patch application, exact
  successful Actions run ID/job ID, artifact ID, digest and attestation.
- Require independently verified GitHub attestation (trusted repository,
  signer workflow and exact source commit, verified run invocation and artifact
  digest) and a matching immutable manifest before reading baseline XML.
  A JSON field called "verified" or a supplied report alone does not suffice.
- Same winetest source, ABI, guest image/dependencies, filters, Xorg dummy +
  fvwm and fresh-prefix/timeout semantics on candidate/GE; seal reports and
  command exit, logs and process completion. Baseline generation must not use
  a patched runner artifact. Protect baseline records and producer workflow
  through reviewed CODEOWNERS/ruleset changes, not this diagnostic.
- The existing standard build artifact only packages the candidate install
  tree; the JUnit test producer and pristine attestation job are absent.
  A fresh build producing the exact winetest executables may be needed.
- Obtain actual pristine XML and replay the genuine test; keep unsupported/skipped
  hardware coverage distinct. GE remains advisory, and incomplete GE cannot be
  reported as a successful GE comparison. C1/C1W and actual known-bug scratch
  reintroduction are separate runtime gates.

Synthetic component tests:
`python3 scripts/tests/test_compare_winetest.py`
Run offline comparator separately for each ABI:
`python3 scripts/compare-winetest.py --baseline pristine.xml --candidate patched.xml --ge ge.xml`.
Exit 0 no newly observed signatures, 1 new signature, 2 incomplete/invalid
baseline or candidate. Incomplete GE is separately reported, never a GE pass.
CLI always reports `comparison_only:true` and `provenance_verified:false`.
