"""Explicit CLI file/folder modes: non-destructive by default."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from test_cli import run
from textclinic.cli_files import clean_folder
from textclinic.files import FileError, clean_file
from textclinic.recipes import Recipe


class FileCLITests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.root = root / "input"
        self.root.mkdir()
        self.output = root / "output"

    def file(self, relative, raw):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return path

    def test_single_explicit_output_dry_run_and_no_clobber(self):
        content = b"TEXTCLINIC_TEST_CONTENT_7C20"
        source = self.file("plain.txt", content + b"\r\n")
        destination = self.output.with_suffix(".txt")
        p = run("clean", str(source), "--dry-run", "--output", str(destination), "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        report = json.loads(p.stdout)
        self.assertTrue(report["dry_run"])
        self.assertTrue(report["changed"])
        self.assertEqual(report["output_bytes"], len(content + b"\n"))
        self.assertEqual(report["source"], str(source))
        self.assertEqual(report["destination"], str(destination))
        self.assertNotIn(content, p.stdout + p.stderr)
        self.assertFalse(destination.exists())
        p = run("clean", str(source), "--output", str(destination), "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(destination.read_bytes(), content + b"\n")
        self.assertEqual(source.read_bytes(), content + b"\r\n")
        p = run("clean", str(source), "--output", str(destination))
        self.assertEqual(p.returncode, 2)
        self.assertEqual(destination.read_bytes(), content + b"\n")

    def test_in_place_is_explicit(self):
        source = self.file("plain.txt", b"abc\r\n")
        p = run("clean", str(source), "--in-place", "--dry-run")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(source.read_bytes(), b"abc\r\n")
        p = run("clean", str(source), "--in-place")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(source.read_bytes(), b"abc\n")

    def test_legacy_raw_arbitrary_suffix_nul_is_preserved_for_scan(self):
        source = self.file("raw.data", b"a\x00b")
        p = run("scan", str(source), "--json")
        self.assertEqual(p.returncode, 1)
        self.assertEqual(json.loads(p.stdout)["counts"], {"control-character": 1})
        p = run("clean", str(source))
        self.assertEqual(p.stdout, b"a\x00b")

    def test_structured_csv_json_value_only_and_check(self):
        csv = self.file("table.csv", "id,name\r\n1,a\u200bb\r\n".encode())
        output = self.output.with_suffix(".csv")
        p = run("check", str(csv), "--csv-column", "name", "--zero-width-space", "--json")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertTrue(json.loads(p.stdout)["changed"])
        p = run("clean", str(csv), "--csv-column", "name", "--zero-width-space", "--output", str(output))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(output.read_bytes(), b"id,name\r\n1,ab\r\n")
        self.assertIn("\u200b".encode(), csv.read_bytes())
        js = self.file("table.json", b'{"key\\u200b":"a\\u200bb","number":1.0}')
        destination = self.output.with_suffix(".json")
        p = run("clean", str(js), "--json-values", "--zero-width-space", "--output", str(destination))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(destination.read_bytes()), {"key\u200b": "ab", "number": 1.0})
        self.assertIn(b"1.0", destination.read_bytes())

    def test_folder_scan_relative_paths_threshold_and_recursion(self):
        self.file("a.txt", "a\u200bb".encode())
        self.file("nested/b.log", "x\u00a0y".encode())
        self.file("ignored.bin", b"\xff")
        p = run("scan", str(self.root), "--json", "--max-findings", "0")
        self.assertEqual(p.returncode, 1, p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["warnings"], 1)
        self.assertEqual({f["path"] for f in report["files"]},
                         {str(Path("a.txt")), str(Path("nested/b.log"))})
        self.assertTrue(all(f["report"]["truncated"] for f in report["files"]))
        p = run("scan", str(self.root), "--no-recursive", "--fail-on", "never", "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(json.loads(p.stdout)["files"]), 1)
        self.file("bad.txt", b"a\xff")
        p = run("scan", str(self.root), "--json")
        self.assertEqual(p.returncode, 2)
        self.assertEqual(len(json.loads(p.stdout)["errors"]), 1)

    def test_folder_advanced_opt_in(self):
        self.file("sample.txt", "pаypal".encode())
        p = run("scan", str(self.root), "--advanced", "--json")
        self.assertEqual(p.returncode, 1, p.stderr)
        self.assertEqual(json.loads(p.stdout)["counts"], {"mixed-script": 1, "possible-confusable": 1})

    def test_folder_output_mirrors_paths_and_reports_skipped(self):
        a = self.file("a.txt", b"hello\r\n")
        b = self.file("nested/b.md", b"bye\r")
        self.file("data.csv", b"x,y\r\n")
        self.file("data.json", b'{}')
        self.file("skip.bin", b"\xff")
        p = run("clean", str(self.root), "--dry-run", "--output-dir", str(self.output), "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual(len(report["files"]), 2)
        self.assertEqual(len(report["skipped"]), 2)
        self.assertEqual(report["written"], [])
        self.assertFalse(self.output.exists())
        p = run("clean", str(self.root), "--output-dir", str(self.output), "--json")
        self.assertEqual(p.returncode, 0, p.stderr)
        report = json.loads(p.stdout)
        self.assertEqual(len(report["written"]), 2)
        self.assertTrue(report["output_directory_created"])
        self.assertFalse(report["partial_output"])
        self.assertEqual((self.output / "a.txt").read_bytes(), b"hello\n")
        self.assertEqual((self.output / "nested/b.md").read_bytes(), b"bye\n")
        self.assertEqual(a.read_bytes(), b"hello\r\n")
        self.assertEqual(b.read_bytes(), b"bye\r")
        self.assertFalse((self.output / "data.csv").exists())
        self.assertFalse((self.output / "skip.bin").exists())

    def test_folder_no_writes_on_preflight_failure_and_unsafe_paths(self):
        a = self.file("a.txt", b"a\r\n")
        self.file("bad.txt", b"\xff")
        p = run("clean", str(self.root), "--output-dir", str(self.output), "--json")
        self.assertEqual(p.returncode, 2, p.stderr)
        report = json.loads(p.stdout)
        self.assertTrue(report["preflight_failed"])
        self.assertEqual(report["written"], [])
        self.assertFalse(self.output.exists())
        p = run("clean", str(self.root), "--output-dir", str(self.root / "inside"))
        self.assertEqual(p.returncode, 2)
        self.assertFalse((self.root / "inside").exists())
        p = run("clean", str(self.root), "--in-place")
        self.assertEqual(p.returncode, 2)
        p = run("clean", str(self.root))
        self.assertEqual(p.returncode, 2)
        self.assertEqual(a.read_bytes(), b"a\r\n")

    def test_folder_partial_output_explicitly_reported(self):
        self.file("a.txt", b"a\r\n")
        self.file("b.txt", b"b\r\n")

        def fail_second(path, *args, **kwargs):
            if not kwargs.get("dry_run") and path.name == "b.txt":
                raise FileError("injected publication failure")
            return clean_file(path, *args, **kwargs)

        with patch("textclinic.cli_files.clean_file", side_effect=fail_second):
            report = clean_folder(self.root, recipe=Recipe(), output_dir=str(self.output),
                                  dry_run=False, csv_columns=None, json_values=False, recursive=True)
        self.assertTrue(report["partial_output"])
        self.assertEqual(report["written"], ["a.txt"])
        self.assertEqual(report["errors"][0]["path"], "b.txt")
        self.assertEqual([f["status"] for f in report["files"]], ["written", "planned"])
        self.assertEqual((self.output / "a.txt").read_bytes(), b"a\n")
        self.assertFalse((self.output / "b.txt").exists())

    def test_file_flags_require_file_and_destination(self):
        for args in [("clean", "--dry-run"), ("clean", "--output", str(self.output)),
                     ("clean", "--json-values"), ("scan", "--no-recursive")]:
            with self.subTest(args=args):
                p = run(*args, data=b"secret")
                self.assertEqual(p.returncode, 2)
                self.assertEqual(p.stdout, b"")
                self.assertNotIn(b"secret", p.stderr)


if __name__ == "__main__":
    unittest.main()
