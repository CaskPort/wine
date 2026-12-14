"""Unit tests for scripts/ci/prefix-delta.py (A4 prefix cumulative delta).

Covers: series order resolution (same rules as apply-patches.sh),
normalization, edit-lines comparison, delta-hash scope, and the
regression case where a single-patch delta differs from the prefix
cumulative (in-situ) effect.
"""
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

CI = Path(__file__).resolve().parents[1] / "ci" / "prefix-delta.py"
spec = spec_from_file_location("prefix_delta", CI)
assert spec is not None and spec.loader is not None
prefix_delta = module_from_spec(spec)
sys.modules[spec.name] = prefix_delta
spec.loader.exec_module(prefix_delta)


class SeriesOrderTests(unittest.TestCase):
    def test_resolve_keeps_series_order_and_skips_comments(self):
        text = (
            "# comment line\n"
            "\n"
            "valve-kernel\n"
            "valve-device-input  # trailing comment\n"
            "   \n"
            "# NEEDS-REBASE valve-old\n"
            "valve-audio\n"
        )
        self.assertEqual(
            prefix_delta.resolve_series(text),
            ["valve-kernel", "valve-device-input", "valve-audio"],
        )

    def test_resolve_matches_apply_patches_rules(self):
        # apply-patches.sh strips '#' comments and ALL whitespace.
        self.assertEqual(prefix_delta.resolve_series("a # x\nb\n"), ["a", "b"])


class NormalizationTests(unittest.TestCase):
    def test_hunk_headers_and_offsets_are_ignored(self):
        d1 = (
            "diff --git a/dlls/x.c b/dlls/x.c\n"
            "--- a/dlls/x.c\n"
            "+++ b/dlls/x.c\n"
            "@@ -10,3 +10,3 @@ fn\n"
            " ctx\n"
            "-old\n"
            "+new\n"
        )
        d2 = (
            "diff --git a/dlls/x.c b/dlls/x.c\n"
            "--- a/dlls/x.c\n"
            "+++ b/dlls/x.c\n"
            "@@ -99,3 +55,3 @@ fn\n"
            " ctx\n"
            "-old\n"
            "+new   \n"
        )
        self.assertEqual(
            prefix_delta.edit_lines(d1), prefix_delta.edit_lines(d2)
        )

    def test_context_moves_do_not_change_equality(self):
        d1 = "@@ -1,3 +1,3 @@\n ctx\n-a\n+b\n"
        d2 = "@@ -50,3 +50,3 @@\n ctx\n-a\n+b\n"
        self.assertTrue(prefix_delta.effects_equal(d1, d2))

    def test_trailing_whitespace_is_normalized(self):
        self.assertTrue(
            prefix_delta.effects_equal("-old \n", "-old\n")
        )


class DeltaHashTests(unittest.TestCase):
    def test_stable_and_workflow_insensitive(self):
        h1 = prefix_delta.delta_hash("base1", "series1", 3, "E")
        h2 = prefix_delta.delta_hash("base1", "series1", 3, "E")
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)

    def test_prefix_index_is_part_of_key(self):
        self.assertNotEqual(
            prefix_delta.delta_hash("b", "s", 1, "E"),
            prefix_delta.delta_hash("b", "s", 2, "E"),
        )


class PrefixVsSingleRegressionTests(unittest.TestCase):
    def test_stacking_effect_differs_from_single_patch(self):
        # P2 was authored against the base (touches l2 and l4), but P1
        # already deleted l2. The in-situ E_2 (diff of C_1 -> C_2) must
        # NOT equal the single-patch text of P2.
        after_p1 = "l1\nl3\nl4\n"  # P1 deleted l2
        after_p2 = "l1\nl3\nl4-new\n"  # rebased P2 rewrote only l4
        e2 = prefix_delta.in_situ_effect(after_p1, after_p2, path="f.c")
        single_p2_text = (
            "diff --git a/f.c b/f.c\n"
            "--- a/f.c\n"
            "+++ b/f.c\n"
            "@@ -1,4 +1,4 @@\n"
            " l1\n"
            "-l2\n"
            "+l2m\n"
            " l3\n"
            "-l4\n"
            "+l4-new\n"
        )
        self.assertFalse(prefix_delta.effects_equal(e2, single_p2_text))

    def test_single_patch_path_is_rejected_for_verdict(self):
        with self.assertRaises(ValueError):
            prefix_delta.effect_from_single_patch("diff --git a/f b/f\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
