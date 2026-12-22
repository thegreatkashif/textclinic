import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


def run(*args, data=b""):
    return subprocess.run([sys.executable, "-m", "textclinic", *args],
                          input=data, capture_output=True, check=False)


class CLITests(unittest.TestCase):
    def test_version(self):
        p = run("--version")
        self.assertEqual(p.returncode, 0)
        self.assertIn(b"0.1.0", p.stdout)

    def test_scan_plain(self):
        p = run("scan", "-", data="سلام नमस्ते".encode())
        self.assertEqual(p.returncode, 0)
        self.assertIn(b"0 findings", p.stdout)

    def test_scan_report(self):
        p = run("scan", "--json", "--max-findings", "1", data="a\u200bb\u202e".encode())
        self.assertEqual(p.returncode, 1)
        report = json.loads(p.stdout)
        self.assertEqual(report["warnings"], 2)
        self.assertTrue(report["truncated"])
        self.assertEqual(len(report["findings"]), 1)
        self.assertNotIn("\u202e".encode(), p.stdout)

    def test_scan_info_exit(self):
        data = "a\u00a0b".encode()
        self.assertEqual(run("scan", data=data).returncode, 0)
        self.assertEqual(run("scan", "--fail-on", "any", data=data).returncode, 1)
        self.assertEqual(run("scan", "--fail-on", "never", data=b"\x01").returncode, 0)

    def test_clean_preserves_language(self):
        p = run("clean", "--spaces", "--report", data="سلام\u00a0دنیا\r\n👩\u200d💻".encode())
        self.assertEqual(p.returncode, 0)
        self.assertEqual(p.stdout.decode(), "سلام دنیا\n👩\u200d💻")
        report = json.loads(p.stderr)
        self.assertTrue(report["changed"])

    def test_clean_check(self):
        p = run("clean", "--check", data=b"a\r\n")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(p.stdout, b"")
        self.assertEqual(run("clean", "--check", data=b"a\n").returncode, 0)

    def test_file_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.txt"
            raw = b"\xef\xbb\xbfa\r\n"
            path.write_bytes(raw)
            p = run("clean", str(path))
            self.assertEqual(p.stdout, b"a\n")
            self.assertEqual(path.read_bytes(), raw)

    def test_invalid_utf8(self):
        p = run("clean", data=b"\xff")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        self.assertIn(b"textclinic:", p.stderr)

    def test_missing_path(self):
        with tempfile.TemporaryDirectory() as directory:
            p = run("scan", str(Path(directory) / "missing"))
            self.assertEqual(p.returncode, 2)

    def test_bad_limit(self):
        self.assertEqual(run("scan", "--max-findings", "-1").returncode, 2)
