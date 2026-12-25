"""CLI opt-in detection and recipe subprocess regressions."""
import json
from pathlib import Path
import tempfile
import unittest

from test_cli import run


class RecipeAdvancedCLITests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.config = Path(temp.name) / "config.json"

    def configure(self, value):
        self.config.write_text(json.dumps(value), encoding="utf-8")

    def test_named_presets_and_flag_override(self):
        raw = "a\u00a0e\u0301 می\u200cروم 👩\u200d💻".encode()
        p = run("clean", "--preset", "plain-text", data=raw)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stdout.decode(), "a é می\u200cروم 👩\u200d💻")
        p = run("clean", "--preset", "plain-text", "--no-spaces", "--no-nfc", data=raw)
        self.assertEqual(p.stdout, raw)
        self.configure({"clean": {"preset": "unicode", "normalize_nfc": False}})
        p = run("clean", "--config", str(self.config), "--preset", "plain-text", data=raw)
        self.assertEqual(p.stdout.decode(), "a e\u0301 می\u200cروم 👩\u200d💻")

    def test_repair_is_opt_in_and_override(self):
        raw = "CafÃ©".encode()
        self.assertEqual(run("clean", data=raw).stdout, raw)
        p = run("clean", "--repair-mojibake", "--preview", "--json", data=raw)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout), {"changed": True, "changes": [
            {"operation": "repair-mojibake", "count": 1},
        ]})
        self.assertNotIn(b"Caf", p.stdout + p.stderr)
        self.assertEqual(run("clean", "--repair-mojibake", data=raw).stdout.decode(), "Café")
        self.configure({"clean": {"repair_mojibake": True}})
        self.assertEqual(run("clean", "--config", str(self.config), "--no-repair-mojibake", data=raw).stdout, raw)

    def test_literal_rules_counts_and_no_rules(self):
        self.configure({"clean": {"rules": [
            {"old": "private", "new": "masked"},
            {"old": "masked", "new": "removed"},
        ]}})
        raw = b"private private"
        args = ("--config", str(self.config))
        p = run("clean", *args, "--preview", "--json", data=raw)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout), {"changed": True, "changes": [
            {"operation": "literal-rule-1", "count": 2},
            {"operation": "literal-rule-2", "count": 2},
        ]})
        for word in (b"private", b"masked", b"removed"):
            self.assertNotIn(word, p.stdout + p.stderr)
        self.assertEqual(run("clean", *args, data=raw).stdout, b"removed removed")
        self.assertEqual(run("clean", *args, "--no-rules", data=raw).stdout, raw)
        self.assertEqual(run("check", *args, data=raw).returncode, 1)

    def test_invalid_recipe_config(self):
        invalid_clean = [
            {"preset": "private-sentinel"},
            {"repair_mojibake": "private-sentinel"},
            {"rules": "private-sentinel"},
            {"rules": [{"old": "", "new": "private-sentinel"}]},
            {"rules": [{"old": "private-sentinel", "new": 1}]},
            {"rules": [{"old": "private-sentinel", "new": "", "regex": True}]},
            {"rules": [{"old": "\ud800", "new": "private-sentinel"}]},
            {"rules": [{"old": "a", "new": "b"}] * 33},
        ]
        for config in [{"clean": obj} for obj in invalid_clean] + [
            {"scan": {"advanced": "private-sentinel"}}
        ]:
            with self.subTest(config=str(config)[:90]):
                self.configure(config)
                p = run("clean", "--config", str(self.config), data=b"private-input")
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b"")
                self.assertNotIn(b"private", p.stderr)

    def test_advanced_only_when_requested_and_config_override(self):
        raw = "pаypal CafÃ©".encode()  # Cyrillic a in first token, reversible corruption in second.
        baseline = run("scan", "--json", data=raw)
        self.assertEqual(baseline.returncode, 0)
        self.assertEqual(json.loads(baseline.stdout)["counts"], {})
        p = run("scan", "--advanced", "--json", "--max-findings", "1", data=raw)
        self.assertEqual(p.returncode, 1)
        report = json.loads(p.stdout)
        self.assertEqual(set(report), set(json.loads(baseline.stdout)))
        self.assertEqual(report["counts"], {"mixed-script": 1, "possible-confusable": 1, "possible-mojibake": 1})
        self.assertTrue(report["truncated"])
        self.assertNotIn(b"paypal", p.stdout + p.stderr)
        self.configure({"scan": {"advanced": True, "json": True}})
        self.assertEqual(run("scan", "--config", str(self.config), data=raw).returncode, 1)
        self.assertEqual(run("scan", "--config", str(self.config), "--no-advanced", data=raw).returncode, 0)

    def test_recipe_output_limit_is_safe_cli_error(self):
        self.configure({"clean": {"rules": [{"old": "a", "new": "aa"}] * 25}})
        p = run("clean", "--config", str(self.config), "--preview", "--json", data=b"a")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        self.assertIn(b"max_output_chars", p.stderr)

    def test_whole_input_limit_only_applies_to_opt_in_modes(self):
        raw = b"x" * (8 * 1024 * 1024 + 1)
        for args in [("scan", "--advanced"), ("clean", "--repair-mojibake", "--preview")]:
            with self.subTest(args=args):
                p = run(*args, data=raw)
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b"")
                self.assertIn(b"8 MiB", p.stderr)
                self.assertNotIn(b"xxxx", p.stderr)


if __name__ == "__main__":
    unittest.main()
