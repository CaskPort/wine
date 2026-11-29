"""Local tests; CASKPORT_WINE_ROOT also checks the pinned repository's real cases."""
from importlib.util import module_from_spec, spec_from_file_location
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "deletion-audit.py"
spec = spec_from_file_location("deletion_audit", SCRIPT)
audit = module_from_spec(spec)
sys.modules[spec.name] = audit
spec.loader.exec_module(audit)


def make_patch(rows, path="dlls/sample/old.c", label="int test(void)", git_only=False):
    old = sum(not row.startswith("+") for row in rows)
    new = sum(not row.startswith("-") for row in rows)
    header = f"diff --git a/{path} b/{path}\n" if git_only else f"--- a/{path}\n+++ b/{path}\n"
    return header + f"@@ -10,{old} +10,{new} @@ {label}\n" + "\n".join(rows) + "\n"


def findings(rows, **kw):
    return audit.report_for_patch("fixture.patch", audit.parse_patch(make_patch(rows, **kw)))[0]


class TextTests(unittest.TestCase):
    def test_deleted_store_and_call(self):
        result = findings([
            "-    if (!copy(buf, &ckey[keyc][i]))",
            "-        ckey[keyc][i] = 0;",
            "+    len = copy(buf, scratch);",
            "     preserve();",
        ])
        ids = {(r["rule"], r["category"], r["symbol"]) for r in result}
        self.assertIn(("unpaired-deletion", "store", "ckey[keyc][i]"), ids)
        self.assertNotIn(("unpaired-deletion", "call", "copy"), ids)
        self.assertEqual(next(r for r in result if r["category"] == "store")["old_line"], 11)

    def test_same_hunk_pair_multiplicity(self):
        result = findings(["- saved = 1;", "- saved = 2;", "+ saved = 3;"], git_only=True)
        self.assertEqual([r["symbol"] for r in result], ["saved"])

    def test_changed_guard_and_added_exits(self):
        result = findings([
            "- if (!target) return STATUS_INVALID_HANDLE;",
            "+ if (target) return STATUS_NOT_IMPLEMENTED;",
            "+ goto done;",
        ])
        self.assertIn("if:!target", [r["symbol"] for r in result])
        self.assertIn("stub-return", [r["category"] for r in result])
        self.assertIn("jump", [r["category"] for r in result])

    def test_comment_and_string_are_not_executable(self):
        result = findings([
            '- TRACE("if (flag) return 0;");',
            '+ TRACE("fixture()");',
            '+ // if (flag) return 0;',
            '+ /* if (flag) return 0; */',
        ])
        self.assertEqual(result, [])

    def test_namespaced_overlay_rule(self):
        common = {"path": "dlls/win32u/message.c",
                  "label": "NTSTATUS server_send_hardware_message(HWND hwnd)"}
        positive = [
            "+    if (steam_overlay_suppresses_hardware_input(flags, input))",
            "+        return STATUS_SUCCESS;",
            "     send();",
        ]
        self.assertIn("overlay-hardware-input-drop", {r["rule"] for r in findings(positive, **common)})
        wrong_fn = findings(positive, path=common["path"], label="int unrelated(void)")
        self.assertNotIn("overlay-hardware-input-drop", {r["rule"] for r in wrong_fn})
        unrelated_exit = findings([
            "+    if (steam_overlay_suppresses_hardware_input(flags, input))",
            "+        debug_log();",
            "+    return STATUS_SUCCESS;",
        ], **common)
        self.assertNotIn("overlay-hardware-input-drop", {r["rule"] for r in unrelated_exit})

    def test_parser_rejects_malformed_input(self):
        p = make_patch(["- x();", "+ y();"])
        for broken in (
            p.replace("+ y();\n", ""),
            p + "+ excess();\n",
            p.replace(" +10,1 ", " +10,2 "),
            p.replace("@@", "@@@", 1),
            "just prose\n",
        ):
            with self.subTest(broken=broken), self.assertRaises(audit.ParseError):
                audit.parse_patch(broken)
        binary = "diff --git a/a b/a\nGIT binary patch\nliteral 2\nabc\n"
        self.assertEqual(audit.parse_patch(binary).opaque, 1)

    def test_old_and_new_coordinates(self):
        p = "--- a/only.c\n+++ /dev/null\n@@ -8,2 +0,0 @@\n- first();\n- second();\n"
        result = audit.report_for_patch("fixture.patch", audit.parse_patch(p))[0]
        self.assertEqual([(r["old_line"], r["new_line"]) for r in result], [(8, None), (9, None)])
        self.assertEqual({r["file"] for r in result}, {"only.c"})

    def test_cli_respects_enabled_order_and_exit_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "patches").mkdir()
            series = root / "patches" / "series.conf"
            series.write_text("# disabled\nz # active\na\n", encoding="utf-8")
            for name in ("a", "z", "disabled"):
                group = root / "patches" / name
                group.mkdir()
                (group / "definition").write_text("test\n", encoding="utf-8")
                (group / "0001-test.patch").write_text(
                    make_patch(["- do_work();", "+ return 0;"]), encoding="utf-8",
                )
            args = [sys.executable, str(SCRIPT), "--root", str(root)]
            p = subprocess.run(args, capture_output=True, text=True, check=True)
            result = json.loads(p.stdout)
            self.assertEqual(result["coverage"]["patch_files"], 2)
            self.assertEqual(
                list(dict.fromkeys(r["patch"] for r in result["findings"])),
                ["patches/z/0001-test.patch", "patches/a/0001-test.patch"],
            )
            self.assertEqual(subprocess.check_output(args, text=True), p.stdout)
            (root / "patches" / "z" / "0001-test.patch").write_text("bad\n", encoding="utf-8")
            p = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(p.returncode, 2)
            self.assertEqual(json.loads(p.stdout)["coverage"]["parsed_files"], 1)
            series.write_text("../escape\n", encoding="utf-8")
            p = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(p.returncode, 2)
            self.assertIn("invalid or repeated series entry", p.stdout)

    @unittest.skipUnless(os.environ.get("CASKPORT_WINE_ROOT"), "real pinned Wine tree not supplied")
    def test_pinned_wine_regressions(self):
        root = Path(os.environ["CASKPORT_WINE_ROOT"])
        result = audit.audit(root)
        self.assertEqual(result["errors"], [])
        self.assertEqual(result["coverage"]["parsed_files"], 650)
        ckey = [
            r for r in result["findings"]
            if r["rule"] == "unpaired-deletion" and r["category"] == "store"
            and r["function_hint"] == "detect_keyboard_layout" and r["symbol"] == "ckey[keyc][i]"
        ]
        self.assertEqual(len(ckey), 2)
        overlays = [r for r in result["findings"] if r["rule"] == "overlay-hardware-input-drop"]
        self.assertEqual(len(overlays), 1)
        self.assertTrue(overlays[0]["patch"].startswith("patches/ge-em-fixups/0007-"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
