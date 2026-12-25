"""Subprocess regressions for explicit report modes and JSON configuration."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def run(*args, data=b"", cwd=None):
    return subprocess.run([sys.executable, "-m", "textclinic", *args],
                          input=data, capture_output=True, check=False, cwd=cwd)


class ModeConfigTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.config = self.directory / "settings.json"

    def configure(self, value):
        self.config.write_text(json.dumps(value), encoding="utf-8")

    def test_check_has_safe_report_and_exit_status(self):
        p = run("check", data=b"private text\r\n")
        self.assertEqual(p.returncode, 1)
        self.assertIn(b"normalize-newlines: 1", p.stdout)
        self.assertNotIn(b"private", p.stdout + p.stderr)
        p = run("check", "--json", data=b"private text\n")
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout), {"changed": False, "changes": []})

    def test_preview_reports_counts_without_cleaned_or_original_text(self):
        sample = self.directory / "sample.txt"
        raw = "\ufeffprivate\u200b\u200b\r\n👩\u200d💻".encode()
        sample.write_bytes(raw)
        p = run("clean", "--preview", "--zero-width-space", "--json", str(sample))
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout), {"changed": True, "changes": [
            {"operation": "remove-leading-bom", "count": 1},
            {"operation": "normalize-newlines", "count": 1},
            {"operation": "remove-zero-width-space", "count": 2},
        ]})
        self.assertNotIn(b"private", p.stdout + p.stderr)
        self.assertEqual(sample.read_bytes(), raw)
        p = run("clean", "--preview", data=raw)
        self.assertEqual(p.returncode, 0)
        self.assertIn(b"normalize-newlines: 1", p.stdout)
        self.assertNotIn(b"private", p.stdout + p.stderr)

    def test_legacy_check_json_opt_in(self):
        p = run("clean", "--check", "--json", data=b"sentinel\r")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout), {"changed": True, "changes": [
            {"operation": "normalize-newlines", "count": 1},
        ]})
        self.assertNotIn(b"sentinel", p.stdout + p.stderr)

    def test_clean_json_requires_report_mode_and_modes_conflict(self):
        for args in [("clean", "--json"), ("clean", "--preview", "--check")]:
            with self.subTest(args=args):
                p = run(*args, data=b"secret")
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b"")
                self.assertNotIn(b"secret", p.stderr)

    def test_scan_config_overrides_and_report_shape(self):
        self.configure({"scan": {"max_findings": 0, "fail_on": "never", "json": True}})
        data = "\u200b\u00a0".encode()
        p = run("--config", str(self.config), "scan", data=data)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["findings"], [])
        self.assertTrue(json.loads(p.stdout)["truncated"])
        p = run("scan", "--config", str(self.config), "--max-findings", "1",
                "--fail-on", "any", data=data)
        self.assertEqual(p.returncode, 1)
        self.assertEqual(len(json.loads(p.stdout)["findings"]), 1)
        p = run("scan", "--config", str(self.config), "--no-json", data=data)
        self.assertEqual(p.returncode, 0)
        self.assertIn(b"2 findings", p.stdout)

    def test_cleanup_config_and_explicit_flags_precedence(self):
        self.configure({"clean": {"remove_zero_width_space": True,
                                  "normalize_newlines": False,
                                  "remove_leading_bom": False}})
        input_text = "\ufeffa\u200bb\r\n"
        p = run("clean", "--config", str(self.config), data=input_text.encode())
        self.assertEqual(p.stdout.decode(), "\ufeffab\r\n")
        p = run("clean", "--config", str(self.config), "--no-zero-width-space",
                "--normalize-newlines", "--remove-leading-bom", data=input_text.encode())
        self.assertEqual(p.stdout.decode(), "a\u200bb\n")
        p = run("check", "--config", str(self.config), "--no-zero-width-space",
                data=input_text.encode())
        self.assertEqual(p.returncode, 0)

    def test_config_is_not_implicitly_loaded(self):
        self.configure({"clean": {"remove_zero_width_space": True}})
        possible = self.directory / ".textclinic.json"
        possible.write_bytes(self.config.read_bytes())
        # Run from another directory with an explicit absolute module path so
        # this test also works with a source checkout using relative PYTHONPATH.
        module_root = str(Path(__file__).resolve().parents[1] / "src")
        env = dict(os.environ, PYTHONPATH=module_root)
        p = subprocess.run([sys.executable, "-m", "textclinic", "clean"],
                           input="a\u200bb".encode(), capture_output=True,
                           cwd=self.directory, env=env, check=False)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stdout.decode(), "a\u200bb")

    def test_invalid_config_never_echoes_values_or_keys(self):
        cases = [
            b'{"private-sentinel": true}',
            b'{"scan": {"private-sentinel": true}}',
            b'{"scan": {"json": "private-sentinel"}}',
            b'{"scan": {"fail_on": "private-sentinel"}}',
            b'{"scan": {"max_findings": true}}',
            b'{"scan": {"max_findings": -1}}',
            b'{"scan": {"max_findings": 1.0}}',
            b'{"clean": {"remove_controls": 1}}',
            b'{"clean": {"remove_controls": null}}',
            b'{"clean": {"remove_controls": NaN}}',
            b'{"clean": {"private-sentinel": false}}',
            b'{"clean": []}',
            b'{"scan": null}',
            b'{"scan": {}, "scan": {"json": true}}',
            b'{"clean":{"remove_controls":true,"remove_controls":false}}',
            b'["private-sentinel"]',
            b'{"invalid":"private-sentinel"',
            b'\xffprivate-sentinel',
            b' ' * 65537,
        ]
        for raw in cases:
            with self.subTest(raw=raw[:80]):
                self.config.write_bytes(raw)
                p = run("scan", "--config", str(self.config), data=b"untouched")
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b"")
                self.assertIn(b"textclinic:", p.stderr)
                self.assertNotIn(b"private-sentinel", p.stderr)
                self.assertNotIn(b"untouched", p.stderr)

    def test_missing_config_has_safe_error(self):
        p = run("scan", "--config", str(self.directory / "private-sentinel"))
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        self.assertNotIn(b"private-sentinel", p.stderr)


if __name__ == "__main__":
    unittest.main()
