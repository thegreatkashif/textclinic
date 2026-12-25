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
        self.assertEqual(p.stdout.strip(), b"0.3.0")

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


    def test_scan_streaming_utf8_and_crlf_boundaries(self):
        # Split a four-byte character and then CRLF across 64 KiB reads.
        from textclinic import scan
        from dataclasses import asdict

        data = b"a" * (65536 - 1) + "👩".encode() + b"x" * (65536 - 4) + b"\r\n"
        data += "\u200b\u00a0".encode()
        expected = asdict(scan(data.decode(), max_findings=2))
        expected["truncated"] = True
        # Convert tuple findings to JSON lists for the comparison.
        expected = json.loads(json.dumps(expected))
        stdin = run("scan", "--json", "--max-findings", "2", data=data)
        self.assertEqual(stdin.returncode, 1)
        self.assertEqual(json.loads(stdin.stdout), expected)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.txt"
            path.write_bytes(data)
            file = run("scan", "--json", "--max-findings", "2", str(path))
            self.assertEqual(file.returncode, 1)
            self.assertEqual(json.loads(file.stdout), expected)
            self.assertEqual(path.read_bytes(), data)

    def test_scan_invalid_utf8_after_read_boundary(self):
        # An incomplete final sequence must not emit a partial report.
        p = run("scan", "--json", data=b"a" * 65536 + b"\xf0\x9f")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(p.stdout, b"")
        self.assertIn(b"textclinic:", p.stderr)

    def test_missing_path(self):
        with tempfile.TemporaryDirectory() as directory:
            p = run("scan", str(Path(directory) / "missing"))
            self.assertEqual(p.returncode, 2)

    def test_bad_limit(self):
        self.assertEqual(run("scan", "--max-findings", "-1").returncode, 2)
