#!/usr/bin/env python3
"""Unit tests for scripts/ci/census.py (Issue #31 A4 census).

Report-only: these tests pin aggregation semantics only; exit-0-only
behaviour of the census gate is asserted by test_census_exit_zero.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "ci"))
import census


EFFECT_ONE_FUNC = """\
diff --git a/dlls/wineps.drv/ps.c b/dlls/wineps.drv/ps.c
--- a/dlls/wineps.drv/ps.c
+++ b/dlls/wineps.drv/ps.c
@@ -1,2 +1,2 @@ PSDRV_Foo
-old_line
+new_line
"""

EFFECT_TWO_FUNCS = """\
diff --git a/dlls/ddraw/ddraw.c b/dlls/ddraw/ddraw.c
--- a/dlls/ddraw/ddraw.c
+++ b/dlls/ddraw/ddraw.c
@@ -1,2 +1,2 @@ ddraw_first
-old1
+new1
@@ -9,2 +9,2 @@ ddraw_second
-old2
+new2
"""


def _row(name, verdict, **kw):
    base = {"patchset": name, "prefix_index": "1", "origin_sha": "abc",
            "verdict": verdict, "verdict_sublabel": "x",
            "omission": "false", "relocated": "false", "evidence_ref": "e"}
    base.update(kw)
    return base


class ParseHunkFunctionsTest(unittest.TestCase):
    def test_one_function_pair(self):
        pairs, non_c = census.parse_hunk_functions(EFFECT_ONE_FUNC)
        self.assertEqual(pairs, {("dlls/wineps.drv/ps.c", "PSDRV_Foo")})
        self.assertEqual(non_c, set())

    def test_two_functions_dedup(self):
        pairs, _ = census.parse_hunk_functions(EFFECT_TWO_FUNCS)
        self.assertEqual(len(pairs), 2)

    def test_duplicate_hunks_same_function_count_once(self):
        pairs, _ = census.parse_hunk_functions(EFFECT_ONE_FUNC + EFFECT_ONE_FUNC)
        self.assertEqual(len(pairs), 1)

    def test_non_c_file_counted_separately(self):
        diff = EFFECT_ONE_FUNC.replace("ps.c", "ps.spec").replace(
            "dlls/wineps.drv/ps.spec", "dlls/wineps.drv/ps.spec")
        pairs, non_c = census.parse_hunk_functions(diff)
        self.assertEqual(pairs, set())
        self.assertEqual(len(non_c), 1)  # one hunk on a non-C file


class BuildCensusTest(unittest.TestCase):
    def test_counts_ratios_and_dual_denominators(self):
        rows_v = [_row("a", "clean"), _row("b", "drift-only"),
                  _row("c", "diverged"), _row("d", "unpairable-conflicted")]
        effects = {"a": EFFECT_ONE_FUNC, "b": EFFECT_ONE_FUNC,
                   "c": EFFECT_TWO_FUNCS, "d": ""}
        rows, summary = census.build_census(
            rows_v, effects, {}, "B" * 40, "S" * 64, 7, adapted_limit=1.0)
        self.assertEqual(summary["counts"],
                         {"clean": 1, "drift-only": 1, "diverged": 1,
                          "unpairable-conflicted": 1})
        self.assertEqual(summary["total"], 4)
        self.assertAlmostEqual(summary["ratios"]["clean"], 0.25)
        # unpairable stays in the denominator
        self.assertIn("unpairable", summary["population"]["note"])
        self.assertEqual(summary["population"]["patch_files"], 7)
        # functions: 1 + 1 + 2 + 0
        self.assertEqual(summary["functions"]["changed_total"], 4)
        self.assertEqual(summary["functions"]["drift_total"], 1)

    def test_cumulative_unique_prefix_scoped(self):
        rows_v = [_row("a", "clean", prefix_index="3")]
        effects = {"a": EFFECT_ONE_FUNC}
        _rows, summary = census.build_census(
            rows_v, effects, {}, "B" * 40, "S" * 64, 1)
        self.assertEqual(summary["functions"]["cumulative_unique"], 1)

    def test_expired_adaptation_demotes_to_diverged(self):
        rows_v = [_row("a", "drift-only")]
        effects = {"a": EFFECT_ONE_FUNC}
        adapt = {"a": {"tag": "TAG-1", "recorded": True, "ref": "r",
                       "expires": "2020-01-01"}}
        rows, summary = census.build_census(
            rows_v, effects, adapt, "B" * 40, "S" * 64, 1,
            today=census.datetime.date(2026, 12, 15))
        self.assertEqual(rows[0]["verdict"], "diverged")
        self.assertEqual(rows[0]["verdict_sublabel"], "adapted-expired")
        self.assertEqual(rows[0]["functions_drift"], 0)
        self.assertEqual(len(summary["adapted_expired"]), 1)

    def test_over_limit_demotes_all_drift(self):
        rows_v = [_row("a", "drift-only"), _row("b", "drift-only")]
        effects = {"a": EFFECT_ONE_FUNC, "b": EFFECT_ONE_FUNC}
        adapt = {"a": {"tag": "T", "recorded": True, "ref": "r"},
                 "b": {"tag": "T", "recorded": True, "ref": "r"}}
        _rows, summary = census.build_census(
            rows_v, effects, adapt, "B" * 40, "S" * 64, 2,
            adapted_limit=0.30)
        self.assertTrue(summary["adapted_over_limit"])
        self.assertEqual(summary["counts"]["drift-only"], 0)
        self.assertEqual(summary["counts"]["diverged"], 2)

    def test_triage_guidance_thresholds(self):
        # diverged below ~20% of changed -> in-place candidate
        rows_v = [_row("a", "diverged"), _row("b", "clean"),
                  _row("c", "clean"), _row("d", "clean"),
                  _row("e", "clean"), _row("f", "clean")]
        effects = {n: EFFECT_ONE_FUNC for n in "abcdef"}
        _rows, summary = census.build_census(
            rows_v, effects, {}, "B" * 40, "S" * 64, 6, adapted_limit=1.0)
        self.assertIn("in-place", summary["triage_guidance"])
        self.assertIn("no re-port", summary["guidance_note"])

    def test_triage_guidance_not_applicable_when_all_unpairable(self):
        rows_v = [_row("a", "unpairable-conflicted"),
                  _row("b", "unpairable-conflicted")]
        effects = {"a": EFFECT_ONE_FUNC, "b": EFFECT_ONE_FUNC}
        _rows, summary = census.build_census(
            rows_v, effects, {}, "B" * 40, "S" * 64, 2)
        self.assertIn("not applicable", summary["triage_guidance"])

    def test_cumulative_unique_collapses_cross_prefix_retouch(self):
        rows_v = [_row("a", "clean"), _row("b", "clean")]
        effects = {"a": EFFECT_ONE_FUNC, "b": EFFECT_ONE_FUNC}
        _rows, summary = census.build_census(
            rows_v, effects, {}, "B" * 40, "S" * 64, 2)
        self.assertEqual(summary["functions"]["changed_total"], 2)
        self.assertEqual(summary["functions"]["cumulative_unique"], 1)

    def test_adapted_limit_denominator_recorded(self):
        rows_v = [_row("a", "clean")]
        _rows, summary = census.build_census(
            rows_v, {"a": EFFECT_ONE_FUNC},
            {}, "B" * 40, "S" * 64, 1)
        self.assertIn("adapted_limit_denominator", summary)


class StateFileTest(unittest.TestCase):
    def test_missing_state_is_unverified(self):
        status, _exp, _act = census.check_state(
            os.path.join(tempfile.mkdtemp(), "nope.json"), "B", "S")
        self.assertEqual(status, "UNVERIFIED")

    def test_changed_key_is_unverified(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "state.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"base_sha": "OLD", "series_sha": "S"}, f)
            status, _exp, _act = census.check_state(p, "NEW", "S")
            self.assertEqual(status, "UNVERIFIED")

    def test_matching_key_is_verified(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "state.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"base_sha": "B", "series_sha": "S"}, f)
            status, _exp, _act = census.check_state(p, "B", "S")
            self.assertEqual(status, "VERIFIED")


if __name__ == "__main__":
    unittest.main()
