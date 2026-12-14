#!/usr/bin/env python3
"""End-to-end wiring test: verdict TSV -> census TSV + summary (Issue #31 A4).

Builds a two-patchset synthetic series in a temp dir, runs
``verdict.main`` then ``census.main`` against it, and asserts the census
outputs. This pins the file contracts between the two stages
(delta/origin filenames, TSV columns); it does not replay a real tree.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "ci"))
import census
import verdict

EFFECT = """\
diff --git a/dlls/wineps.drv/ps.c b/dlls/wineps.drv/ps.c
--- a/dlls/wineps.drv/ps.c
+++ b/dlls/wineps.drv/ps.c
@@ -1,2 +1,2 @@ PSDRV_Foo
-old_line
+new_line
"""


class CensusPipelineTest(unittest.TestCase):
    def test_verdict_to_census_files(self):
        with tempfile.TemporaryDirectory() as d:
            series = os.path.join(d, "series.conf")
            with open(series, "w", encoding="utf-8") as f:
                f.write("# synthetic e2e series\nalpha\nbeta\n")
            patches = os.path.join(d, "patches")
            for name in ("alpha", "beta"):
                pdir = os.path.join(patches, name)
                os.makedirs(pdir)
                with open(os.path.join(pdir, "0001-x.patch"),
                          "w", encoding="utf-8") as f:
                    f.write("dummy\n")
            effects = os.path.join(d, "effects")
            os.makedirs(effects)
            with open(os.path.join(effects, "prefix-0001-alpha.delta"),
                      "w", encoding="utf-8") as f:
                f.write(EFFECT)
            with open(os.path.join(effects, "prefix-0002-beta.delta"),
                      "w", encoding="utf-8") as f:
                f.write("")
            origins = os.path.join(d, "origins")
            os.makedirs(origins)
            # alpha's origin effect is byte-identical to the candidate.
            with open(os.path.join(origins, "alpha.origin.diff"),
                      "w", encoding="utf-8") as f:
                f.write(EFFECT)
            # beta has no origin file -> unknown origin.
            lock = os.path.join(d, "lock.txt")
            with open(lock, "w", encoding="utf-8") as f:
                f.write("alpha|https://example.invalid/r.git|abc123|base1\n")
            verdict_tsv = os.path.join(d, "verdict.tsv")
            verdict_summary = os.path.join(d, "verdict-summary.json")
            self.assertEqual(verdict.main([
                "--lock", lock, "--series", series,
                "--effects-dir", effects, "--origin-effects-dir", origins,
                "--base-sha", "B" * 40,
                "--out-tsv", verdict_tsv, "--out-summary", verdict_summary,
            ]), 0)

            census_tsv = os.path.join(d, "census.tsv")
            summary_path = os.path.join(d, "summary.json")
            state_path = os.path.join(d, "state.json")
            self.assertEqual(census.main([
                "--verdict-tsv", verdict_tsv, "--effects-dir", effects,
                "--series", series, "--patches-dir", patches,
                "--base-sha", "B" * 40,
                "--out-tsv", census_tsv, "--out-summary", summary_path,
                "--out-state", state_path,
            ]), 0)

            with open(summary_path, encoding="utf-8") as f:
                summary = json.load(f)
            self.assertEqual(summary["counts"]["clean"], 1)
            self.assertEqual(summary["counts"]["unpairable-conflicted"], 1)
            self.assertEqual(summary["total"], 2)
            self.assertEqual(summary["population"]["patch_files"], 2)
            self.assertEqual(summary["functions"]["changed_total"], 1)
            self.assertEqual(summary["state"], "UNVERIFIED")
            with open(state_path, encoding="utf-8") as f:
                state = json.load(f)
            self.assertEqual(state["base_sha"], "B" * 40)
            # Second run against the recorded state verifies the key.
            self.assertEqual(census.main([
                "--verdict-tsv", verdict_tsv, "--effects-dir", effects,
                "--series", series, "--patches-dir", patches,
                "--base-sha", "B" * 40,
                "--expected-state", state_path,
                "--out-tsv", census_tsv, "--out-summary", summary_path,
            ]), 0)
            with open(summary_path, encoding="utf-8") as f:
                summary = json.load(f)
            self.assertEqual(summary["state"], "VERIFIED")
            with open(census_tsv, encoding="utf-8") as f:
                lines = f.read().splitlines()
            self.assertEqual(len(lines), 3)  # header + 2 rows
            self.assertTrue(lines[0].startswith("patchset\tprefix_index"))


if __name__ == "__main__":
    unittest.main()
