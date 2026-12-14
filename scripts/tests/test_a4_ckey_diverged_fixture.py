"""A4 diverged regression fixture: valve-graphics-wsi ckey drop (Issue #31).

Origin pin (fixed):
  Origin-Repo: https://github.com/ValveSoftware/wine.git
  Origin-SHA:  b18c88ca34af6b6eb7983a7d17dc362d716a0093
  Base-SHA:    2528aff2620 (Release 11.21)
  Patchset:    valve-graphics-wsi (0001-valve-graphics-wsi.patch)
  Target:      dlls/winex11.drv/keyboard.c :: detect_keyboard_layout()
  Prefix:      series.conf L19-26 cumulative
               valve-extra-modules -> valve-build -> valve-common-interfaces
               -> valve-runtime-server -> valve-kernel -> valve-device-input
               -> valve-native-overrides -> valve-graphics-wsi

Proven divergence (text-level, re-verified in-repo):
  The pre-fix 0001 (parent of 5a7cd880354) deleted all three
  ``ckey[keyc][i]`` write systems in detect_keyboard_layout()
  (XkbTranslateKeySym destination, keysym&0xFF fallback,
  KEYBOARD_MapDeadKeysym dead-key path) and replaced them with
  buf/bufW locals + TRACE only. The origin leaves this region
  unchanged (identical to base), so origin E_i is empty here while
  candidate E_i carries the ckey-drop delta. Post-fix dcacebbdfb1
  deleted the hunk verbatim (region back to no-op), which is the
  control case below.
  Evidence: docs/verification/ISSUES.md #1,
  docs/verification/FINDINGS-wine-input.md (keyboard item 3),
  commits 5a7cd880354 (first restore) and dcacebbdfb1 (verbatim
  restore, PR #37 merge 8d16547f2ea).

Scope note:
  This fixture asserts the textual prefix-effect divergence through
  the real verdict.decide() path. Runtime XKB proof (synthetic US/JP
  input) and Valve-remote fetch remain open per t_326a9eec and are
  NOT claimed here. Origin-faithful bugs (e.g. overlay input-drop,
  ISSUES.md #2) are deliberately excluded.

Conventions: unittest, stdlib only, no Wine build, no tree mutation.
"""

import sys
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
CI = REPO_ROOT / "scripts" / "ci" / "verdict.py"
spec = spec_from_file_location("verdict", CI)
assert spec is not None and spec.loader is not None
verdict_mod = module_from_spec(spec)
sys.modules[spec.name] = verdict_mod
spec.loader.exec_module(verdict_mod)

decide = verdict_mod.decide

ORIGIN_SHA = "b18c88ca34af6b6eb7983a7d17dc362d716a0093"
BASE_SHA = "2528aff2620"
PATCHSET = "valve-graphics-wsi"

# series.conf L19-26 prefix chain ending at the target patchset.
PREFIX_CHAIN = (
    "valve-extra-modules",
    "valve-build",
    "valve-common-interfaces",
    "valve-runtime-server",
    "valve-kernel",
    "valve-device-input",
    "valve-native-overrides",
    "valve-graphics-wsi",
)

# Origin E_i for this region: empty (origin == base here).
ORIGIN_EFFECT = ""

# Candidate E_i (pre-fix): the exact edit lines of the ckey-drop hunk
# from 5a7cd880354^ :0001-valve-graphics-wsi.patch
# (dlls/winex11.drv/keyboard.c, detect_keyboard_layout).
# Context lines are ignored by the detector; edit lines are verbatim.
CANDIDATE_DIVERGED = (
    "diff --git a/dlls/winex11.drv/keyboard.c"
    " b/dlls/winex11.drv/keyboard.c\n"
    "--- a/dlls/winex11.drv/keyboard.c\n"
    "+++ b/dlls/winex11.drv/keyboard.c\n"
    "@@ -1819,19 +1819,17 @@ static unsigned int"
    " detect_keyboard_layout( Display *display, XModifierKeymap *m\n"
    " \t/* Allow both one-byte and two-byte national keysyms */\n"
    " \tif ((keysym < 0x8000) && (keysym != ' '))\n"
    "         {\n"
    "-            if (!XkbTranslateKeySym(display, &keysym, 0,"
    " &ckey[keyc][i], 1, NULL))\n"
    "-            {\n"
    '-                TRACE("XKB could not translate keysym %04lx\\n",'
    " keysym);\n"
    "-                /* FIXME: query what keysym is used as Mode_switch,"
    " fill XKeyEvent\n"
    "-                 * with appropriate ShiftMask and Mode_switch,"
    " use XLookupString\n"
    "-                 * to get character in the local encoding.\n"
    "-                 */\n"
    "-                ckey[keyc][i] = keysym & 0xFF;\n"
    "-            }\n"
    "+            char buf[32];\n"
    "+            WCHAR bufW[32];\n"
    "+            int len, lenW;\n"
    "+            KeySym orig_keysym = keysym;\n"
    "+            len = XkbTranslateKeySym(display, &keysym, 0, buf,"
    " sizeof(buf), NULL);\n"
    "+            lenW = ntdll_umbstowcs(buf, len, bufW,"
    " ARRAY_SIZE(bufW));\n"
    "+            if (lenW < ARRAY_SIZE(bufW))\n"
    "+                bufW[lenW] = 0;\n"
    '+            TRACE("keycode %u ckey-drop fixture\\n");\n'
    "         }\n"
    "-^Ielse {\n"
    "-^I  ckey[keyc][i] = KEYBOARD_MapDeadKeysym(keysym);\n"
    "-^I}\n"
)

# Candidate E_i (post-fix, dcacebbdfb1): hunk deleted, region no-op.
CANDIDATE_CLEAN = ""


def decide_ckey(candidate_effect, **over):
    kw = dict(
        origin_effect=ORIGIN_EFFECT,
        candidate_effect=candidate_effect,
        origin_sha=ORIGIN_SHA,
        mapping_ok=True,
        apply_ok=True,
        omission=False,
        adaptations=None,
        evidence_ref="prefix-0008-valve-graphics-wsi:ckey-drop",
    )
    kw.update(over)
    return decide(**kw)


class CkeyDropDivergedTests(unittest.TestCase):
    def test_fixture_matches_proven_patch_shape(self):
        removed = [
            line
            for line in CANDIDATE_DIVERGED.splitlines()
            if line.startswith("-") and not line.startswith("--- ")
        ]
        added = [
            line
            for line in CANDIDATE_DIVERGED.splitlines()
            if line.startswith("+") and not line.startswith("+++ ")
        ]
        # All three dropped write systems are present on the - side ...
        self.assertEqual(
            sum("ckey[keyc][i]" in line for line in removed), 3
        )
        # ... and none survive on the + side (all-zero table forever).
        self.assertFalse(
            any("ckey[keyc][i]" in line for line in added)
        )

    def test_prefix_chain_matches_series_conf(self):
        text = (REPO_ROOT / "patches" / "series.conf").read_text(
            encoding="utf-8"
        )
        order = verdict_mod._pd().resolve_series(text)
        idx = [order.index(name) for name in PREFIX_CHAIN]
        self.assertEqual(idx, sorted(idx))
        self.assertEqual(order[idx[-1]], PATCHSET)

    def test_diverged_through_real_verdict(self):
        r = decide_ckey(CANDIDATE_DIVERGED)
        self.assertEqual(r["verdict"], "diverged")
        self.assertEqual(r["sublabel"], "content-diverged")
        self.assertIn("reason", r)

    def test_diverged_is_not_unpairable_nor_conflict(self):
        r = decide_ckey(CANDIDATE_DIVERGED)
        self.assertNotEqual(r["verdict"], "unpairable-conflicted")
        self.assertFalse(r["omission"])
        self.assertFalse(r["relocated"])

    def test_control_clean_after_verbatim_restore(self):
        r = decide_ckey(CANDIDATE_CLEAN)
        self.assertEqual(r["verdict"], "clean")
        self.assertEqual(r["sublabel"], "identical")


if __name__ == "__main__":
    unittest.main(verbosity=2)
