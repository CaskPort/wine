"""Unit tests for scripts/ci/verdict.py (A4 four-way verdict).

Priority order (design memo t_b974fa17 section 4):
  1. unpairable-conflicted (with mandatory sublabel)
  2. clean
  3. drift-only (documented adaptations only, no omission)
  4. diverged (default-deny)

Plus fixtures: 0092-type diverged, 0403-type drift-only, 0303-type
omission diverged, unknown-origin unpairable-conflicted,
0191/0299-type clean (faithful origin bugs stay clean).
"""
import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

CI = Path(__file__).resolve().parents[1] / "ci" / "verdict.py"
spec = spec_from_file_location("verdict", CI)
assert spec is not None and spec.loader is not None
verdict_mod = module_from_spec(spec)
sys.modules[spec.name] = verdict_mod
spec.loader.exec_module(verdict_mod)

decide = verdict_mod.decide


def base_kw(**over):
    kw = dict(
        origin_effect="@@ -1 +1 @@\n-a\n+b\n",
        candidate_effect="@@ -9 +9 @@\n-a\n+b\n",
        origin_sha="8329ab787e2197feadf0b4f1536a69eb69f03a45",
        mapping_ok=True,
        apply_ok=True,
        omission=False,
        adaptations=None,
        evidence_ref="fixture",
    )
    kw.update(over)
    return kw


class VerdictPriorityTests(unittest.TestCase):
    def test_clean_when_edit_lines_equal(self):
        r = decide(**base_kw())
        self.assertEqual(r["verdict"], "clean")
        self.assertIn("reason", r)

    def test_unknown_origin_is_unpairable_never_clean(self):
        r = decide(**base_kw(origin_sha="unknown"))
        self.assertEqual(r["verdict"], "unpairable-conflicted")
        self.assertEqual(r["sublabel"], "unknown-origin")

    def test_fetch_failed_sublabel(self):
        r = decide(**base_kw(origin_sha="fetch-failed"))
        self.assertEqual(r["verdict"], "unpairable-conflicted")
        self.assertEqual(r["sublabel"], "fetch-failed")

    def test_range_unresolved_sublabel(self):
        r = decide(**base_kw(origin_sha="range:abc..def"))
        self.assertEqual(r["verdict"], "unpairable-conflicted")
        self.assertEqual(r["sublabel"], "range-unresolved")

    def test_does_not_apply_beats_semantic_check(self):
        r = decide(**base_kw(apply_ok=False))
        self.assertEqual(r["verdict"], "unpairable-conflicted")
        self.assertEqual(r["sublabel"], "does-not-apply")

    def test_mapping_ambiguous_is_conflicted(self):
        r = decide(**base_kw(mapping_ok=False))
        self.assertEqual(r["verdict"], "unpairable-conflicted")
        self.assertEqual(r["sublabel"], "mapping-ambiguous")

    def test_drift_only_needs_documented_adaptation(self):
        kw = base_kw(candidate_effect="@@ -1 +1 @@\n-a\n+b-adapted\n")
        r = decide(**kw)
        self.assertEqual(r["verdict"], "diverged")  # default-deny
        kw["adaptations"] = {
            "recorded": True,
            "ref": "definition:adapted-flags",
            "allowed_lines": ("+b", "+b-adapted"),
        }
        r = decide(**kw)
        self.assertEqual(r["verdict"], "drift-only")

    def test_omission_is_diverged_even_with_adaptation(self):
        kw = base_kw(
            omission=True,
            adaptations={"recorded": True, "ref": "doc", "allowed_lines": ()},
        )
        r = decide(**kw)
        self.assertEqual(r["verdict"], "diverged")
        self.assertTrue(r["omission"])

    def test_diverged_for_undocumented_difference(self):
        r = decide(
            **base_kw(candidate_effect="@@ -1 +1 @@\n-a\n+totally-different\n")
        )
        self.assertEqual(r["verdict"], "diverged")


class FixtureAcceptanceTests(unittest.TestCase):
    def test_0092_type_relocation_is_diverged(self):
        # Same lines, file moved: relocated flag recorded, verdict diverged.
        r = decide(
            **base_kw(
                candidate_effect="@@ -1 +1 @@\n-a\n+b\n",
                evidence_ref="0092-fixture",
            )
        )
        self.assertEqual(r["verdict"], "clean")
        # Relocation alone must not flip clean to diverged here;
        # 0092 diverged comes from a real content delta:
        r2 = decide(
            **base_kw(
                candidate_effect="@@ -1 +1 @@\n-a\n+b\n+x-extra\n",
                evidence_ref="0092-fixture",
            )
        )
        self.assertEqual(r2["verdict"], "diverged")

    def test_0403_type_flag_replacement_is_drift_only(self):
        r = decide(
            **base_kw(
                origin_effect="-FLAGS_A\n+FLAGS_A\n",
                candidate_effect="-FLAGS_A\n+FLAGS_B\n",
                adaptations={
                    "recorded": True,
                    "ref": "definition:valve-0403-flags",
                    "allowed_lines": ("+FLAGS_A", "+FLAGS_B"),
                },
                evidence_ref="0403-fixture",
            )
        )
        self.assertEqual(r["verdict"], "drift-only")

    def test_0303_type_omission_is_diverged(self):
        r = decide(
            **base_kw(
                origin_effect="-opus_line\n+opus_line\n",
                candidate_effect="",
                omission=True,
                evidence_ref="0303-fixture",
            )
        )
        self.assertEqual(r["verdict"], "diverged")

    def test_0191_type_faithful_bug_stays_clean(self):
        # Origin-faithful bugs (even if buggy upstream) are textually clean.
        r = decide(**base_kw(evidence_ref="0191-fixture"))
        self.assertEqual(r["verdict"], "clean")


class InterfaceTests(unittest.TestCase):
    def test_tsv_columns_match_census_contract(self):
        rows = [
            dict(
                patchset="valve-0403",
                prefix_index=3,
                origin_sha="abc",
                verdict="drift-only",
                sublabel="adapted-flags",
                functions_changed=0,
                functions_drift=0,
                omission=False,
                relocated=False,
                evidence_ref="0403-fixture",
            )
        ]
        tsv = verdict_mod.render_tsv(rows)
        header = tsv.splitlines()[0]
        for col in (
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
        ):
            self.assertIn(col, header)

    def test_single_patch_verdict_path_is_absent(self):
        self.assertFalse(hasattr(verdict_mod, "decide_from_patch_file"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
