import csv
import io
import json
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from textclinic import CleanOptions, clean, scan
from textclinic.files import FileError, clean_file, iter_files, scan_file
from textclinic.files import _opened_matches, _open_source, _source, _unchanged


class FilesTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.directory = Path(self.workspace.name).resolve()

    def put(self, name, text):
        path = self.directory / name
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)
        return path

    def test_scan_chunk_boundaries(self):
        text = "\ufeffα\r\nمی\u200cروم\u200b👩\u200d💻"
        source = self.put("sample.txt", text)
        for size in (1, 2, 3, 5, 123):
            with self.subTest(size=size):
                self.assertEqual(scan_file(source, chunk_size=size), scan(text))
        self.assertEqual(scan_file(source, max_findings=0).total, scan(text).total)

    def test_stream_clean_matches_core_and_keeps_original(self):
        text = "\ufeff\ufeff\u200ba\u00a0b\r\n👩\u200d💻\rمی\u200cروم\u202e\x01\r"
        source = self.put("input.txt", text)
        options = CleanOptions(remove_zero_width_space=True,
                               replace_nonbreaking_spaces=True,
                               remove_controls=True, remove_bidi_controls=True)
        for size in (1, 2, 3, 5, 65536):
            with self.subTest(size=size):
                destination = self.directory / f"out-{size}.txt"
                result = clean_file(source, destination, options=options, chunk_size=size)
                expected = clean(text, options)
                self.assertEqual(destination.read_bytes(), expected.text.encode("utf-8"))
                self.assertEqual(result.changes, expected.changes)
                self.assertEqual(result.bytes_written, len(destination.read_bytes()))
                self.assertTrue(result.changed)
                self.assertEqual(source.read_bytes(), text.encode("utf-8"))

    def test_stream_large_dry_run_ignores_whole_document_limit(self):
        text = "x\u200b" * 10000
        source = self.put("large.log", text)
        result = clean_file(source, dry_run=True, max_document_bytes=5, max_output_bytes=5,
                            chunk_size=7, options=CleanOptions(remove_zero_width_space=True))
        self.assertEqual(result.bytes_written, 10000)
        self.assertEqual(result.destination, None)
        self.assertEqual(list(self.directory.iterdir()), [source])
        self.assertTrue(result.changed)

    def test_nonlocal_options_limit_and_valid_nfc(self):
        source = self.put("decomposed.txt", "e\u0301   \r\n")
        options = CleanOptions(normalize_nfc=True, trim_line_endings=True)
        target = self.directory / "clean.txt"
        with self.assertRaises(FileError):
            clean_file(source, target, options=options, max_document_bytes=1)
        self.assertFalse(target.exists())
        result = clean_file(source, target, options=options, max_document_bytes=100)
        self.assertEqual(target.read_bytes(), "é\n".encode())
        self.assertTrue(result.changed)

    def test_invalid_utf8_after_good_chunks_and_nul(self):
        for raw in (b"good" * 20 + b"\xff", b"good" * 20 + b"\x00", b"good\xe2\x82"):
            source = self.put("broken.txt", raw)
            target = self.directory / "clean.txt"
            with self.assertRaisesRegex(FileError, "invalid UTF-8|NUL"):
                scan_file(source, chunk_size=3)
            with self.assertRaisesRegex(FileError, "invalid UTF-8|NUL"):
                clean_file(source, target, chunk_size=3)
            with self.assertRaisesRegex(FileError, "invalid UTF-8|NUL"):
                clean_file(source, overwrite=True, chunk_size=3)
            self.assertFalse(target.exists())
            self.assertEqual(source.read_bytes(), raw)
            self.assertEqual(list(self.directory.iterdir()), [source])

    def test_no_overwrite_without_explicit_permission(self):
        source = self.put("original.txt", "value\ufeff")
        other = self.put("other.txt", "untouched")
        with self.assertRaises(FileError):
            clean_file(source)
        with self.assertRaises(FileError):
            clean_file(source, source)
        with self.assertRaises(FileError):
            clean_file(source, other)
        with self.assertRaises(FileError):
            clean_file(source, other, overwrite=True)
        self.assertEqual(other.read_bytes(), b"untouched")

    def test_overwrite_preserves_mode_and_noop_does_not_replace(self):
        source = self.put("content.txt", "\ufefftext\r\n")
        if os.name != "nt":
            source.chmod(0o640)
        old_mode = stat.S_IMODE(source.stat().st_mode)
        report = clean_file(source, overwrite=True)
        self.assertTrue(report.changed)
        self.assertEqual(source.read_bytes(), b"text\n")
        self.assertEqual(stat.S_IMODE(source.stat().st_mode), old_mode)
        identity = source.stat()
        report = clean_file(source, overwrite=True)
        self.assertFalse(report.changed)
        self.assertEqual(source.stat().st_mtime_ns, identity.st_mtime_ns)
        self.assertEqual(source.stat().st_ino, identity.st_ino)

    def test_hardlink_and_symlinks_are_safe(self):
        source = self.put("source.txt", "\ufefftext")
        hard = self.directory / "hard.txt"
        try:
            os.link(source, hard)
        except OSError:
            self.skipTest("hard links unavailable")
        with self.assertRaisesRegex(FileError, "hard-linked"):
            clean_file(source, overwrite=True)
        with self.assertRaises(FileError):
            clean_file(source, hard)
        self.assertEqual(hard.read_bytes(), source.read_bytes())
        link = self.directory / "linked.txt"
        linked_directory = self.directory / "linkdir"
        real_directory = self.directory / "real"
        real_directory.mkdir()
        try:
            link.symlink_to(source)
            linked_directory.symlink_to(real_directory, target_is_directory=True)
        except OSError:
            self.skipTest("symbolic links unavailable")
        with self.assertRaises(FileError):
            scan_file(link)
        with self.assertRaises(FileError):
            clean_file(source, link)
        with self.assertRaises(FileError):
            clean_file(source, linked_directory / "clean.txt")
        with self.assertRaises(FileError):
            list(iter_files(linked_directory))
        self.assertFalse((real_directory / "clean.txt").exists())

    def test_copy_is_race_safe(self):
        source = self.put("source.txt", "test")
        target = self.directory / "target.txt"
        original_link = os.link

        def competing_writer(src, dst):
            Path(dst).write_bytes(b"someone else's bytes")
            return original_link(src, dst)

        with patch("textclinic.files.os.link", side_effect=competing_writer):
            with self.assertRaisesRegex(FileError, "destination already exists"):
                clean_file(source, target)
        self.assertEqual(target.read_bytes(), b"someone else's bytes")
        self.assertEqual(source.read_bytes(), b"test")
        self.assertFalse(any(self.directory.glob(".textclinic-*")))

    def test_iter_files_filter_and_no_symlink_traversal(self):
        first = self.put("a.TXT", "x")
        self.put("b.exe", "x")
        folder = self.directory / "folder"
        folder.mkdir()
        nested = self.put("folder/nested.JSON", "{}")
        link = self.directory / "linked-folder"
        try:
            link.symlink_to(folder, target_is_directory=True)
        except OSError:
            pass
        self.assertEqual(list(iter_files(self.directory)), [first, nested])
        self.assertEqual(list(iter_files(self.directory, recursive=False)), [first])
        self.assertEqual(list(iter_files(self.directory, suffixes=(".json",))), [nested])

    def test_csv_selection_preserves_other_fields(self):
        raw = '\ufeffid,name,note\r\n1,"inv\u200boice","a\r\nb\u200b"\r\n'
        source = self.put("rows.csv", raw)
        target = self.directory / "new.csv"
        with self.assertRaises(FileError):
            clean_file(source, target)
        report = clean_file(source, target, csv_columns=["name"],
                            options=CleanOptions(remove_zero_width_space=True))
        actual = target.read_bytes().decode("utf-8-sig")
        records = list(csv.reader(io.StringIO(actual, newline="")))
        self.assertEqual(records, [["id", "name", "note"], ["1", "invoice", "a\r\nb\u200b"]])
        self.assertTrue(target.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.assertEqual(source.read_bytes(), raw.encode())
        self.assertTrue(report.notes)

    def test_csv_duplicate_and_malformed_rows_rejected(self):
        for data in ('x,x\n1,2', 'x,y\n1', 'x,y\n1,2,3', 'x,y\n"unterminated', ',y\n1,2'):
            source = self.put("data.csv", data)
            target = self.directory / "out.csv"
            with self.assertRaises(FileError):
                clean_file(source, target, csv_columns=["x"])
            self.assertFalse(target.exists())
            self.assertEqual(list(self.directory.iterdir()), [source])

    def test_csv_noop_preserves_original_serialization(self):
        raw = 'a,b\n"plain",unchanged\n'
        source = self.put("data.csv", raw)
        target = self.directory / "out.csv"
        result = clean_file(source, target, csv_columns=["a"])
        self.assertFalse(result.changed)
        self.assertEqual(target.read_bytes(), raw.encode())

    def test_json_only_values_and_exact_number_lexemes(self):
        raw = '{"k\\u200b":"va\\u200blue","number":123.123456789123456789,"large":1e400,"nested":[true,null,{"untouched":"می\\u200cروم"}]}'
        source = self.put("data.json", raw)
        target = self.directory / "out.json"
        with self.assertRaises(FileError):
            clean_file(source, target)
        report = clean_file(source, target, json_values=True,
                            options=CleanOptions(remove_zero_width_space=True))
        actual = target.read_bytes().decode()
        result = json.loads(actual)
        self.assertEqual(result["k\u200b"], "value")
        self.assertEqual(result["nested"], [True, None, {"untouched": "می\u200cروم"}])
        self.assertIn("123.123456789123456789", actual)
        self.assertIn("1e400", actual)
        self.assertTrue(report.notes)

    def test_json_duplicate_and_nonstandard_constants_rejected(self):
        for data in ('{"x":1,"x":2}', '{"x":{"a":1,"\\u0061":2}}', '{"x":NaN}', '{"x":', '{"x":Infinity}'):
            source = self.put("broken.json", data)
            target = self.directory / "out.json"
            with self.assertRaises(FileError):
                clean_file(source, target, json_values=True)
            self.assertFalse(target.exists())

    def test_dry_run_and_written_result_match(self):
        source = self.put("text.json", '{"v":"in\\u200bvoice"}')
        options = CleanOptions(remove_zero_width_space=True)
        dry = clean_file(source, dry_run=True, json_values=True, options=options)
        self.assertEqual(list(self.directory.iterdir()), [source])
        actual = clean_file(source, self.directory / "out.json", json_values=True, options=options)
        self.assertEqual((dry.changes, dry.bytes_written, dry.changed),
                         (actual.changes, actual.bytes_written, actual.changed))


    def test_recipe_streamable_or_bounded_and_mutually_exclusive(self):
        from textclinic.recipes import LiteralRule, Recipe
        source = self.put("recipe.txt", "café​")
        base = Recipe(CleanOptions(remove_zero_width_space=True))
        with self.assertRaises(FileError):
            clean_file(source, dry_run=True, recipe=base, options=CleanOptions())
        result = clean_file(source, dry_run=True, recipe=base,
                            max_document_bytes=1, chunk_size=1)
        self.assertEqual(result.bytes_written, len("café".encode()))
        rule = Recipe(rules=(LiteralRule("café", "tea"),))
        with self.assertRaises(FileError):
            clean_file(source, dry_run=True, recipe=rule, max_document_bytes=1)
        destination = self.directory / "out.txt"
        clean_file(source, destination, recipe=rule)
        self.assertEqual(destination.read_bytes(), "tea​".encode())

    def test_recipe_only_touches_selected_structured_values(self):
        from textclinic.recipes import LiteralRule, Recipe
        rule = Recipe(rules=(LiteralRule("foo", "bar"),))
        csv_source = self.put("data.csv", "x,y\nfoo,foo\n")
        csv_target = self.directory / "out.csv"
        clean_file(csv_source, csv_target, csv_columns=["x"], recipe=rule)
        self.assertEqual(list(csv.reader(io.StringIO(csv_target.read_bytes().decode()))),
                         [["x", "y"], ["bar", "foo"]])
        json_source = self.put("data.json", '{"foo":"foo","nested":["foo"]}')
        json_target = self.directory / "out.json"
        clean_file(json_source, json_target, json_values=True, recipe=rule)
        self.assertEqual(json.loads(json_target.read_bytes()), {"foo": "bar", "nested": ["bar"]})

    def test_recipe_roundtrip_noop_does_not_reserialize(self):
        from textclinic.recipes import LiteralRule, Recipe
        rule = Recipe(rules=(LiteralRule("foo", "bar"), LiteralRule("bar", "foo")))
        for suffix, raw, args in (
            ("csv", 'x,y\n"foo",foo\n', {"csv_columns": ["x"]}),
            ("json", '{  "x": "foo"  }', {"json_values": True}),
        ):
            source = self.put(f"data.{suffix}", raw)
            target = self.directory / f"out.{suffix}"
            result = clean_file(source, target, recipe=rule, **args)
            self.assertTrue(result.changes)
            self.assertFalse(result.changed)
            self.assertEqual(target.read_bytes(), raw.encode())


    def test_aggregate_recipe_expansion_limits_structured_outputs(self):
        from textclinic.recipes import LiteralRule, Recipe
        rule = Recipe(rules=(LiteralRule("x", "Y" * 40),))
        for suffix, raw, args in (
            ("csv", "a,b\nx,x\n", {"csv_columns": ["a", "b"]}),
            ("json", '{"a":"x","b":"x"}', {"json_values": True}),
        ):
            with self.subTest(suffix=suffix):
                source = self.put(f"source.{suffix}", raw)
                target = self.directory / f"out.{suffix}"
                for mode in ({"destination": target}, {"dry_run": True}, {"overwrite": True}):
                    with self.assertRaisesRegex(FileError, "output limit|byte limit"):
                        clean_file(source, recipe=rule, max_output_bytes=60, **args, **mode)
                    self.assertFalse(target.exists())
                    self.assertEqual(source.read_bytes(), raw.encode())
                    self.assertFalse(any(self.directory.glob(".textclinic-*")))

    def test_json_serialized_escape_overhead_bounded(self):
        from textclinic.recipes import LiteralRule, Recipe
        source = self.put("source.json", '{"v":"x"}')
        rule = Recipe(rules=(LiteralRule("x", "😀" * 3),))
        # 12 UTF-8 bytes becomes 36 ASCII escape bytes plus JSON syntax.
        with self.assertRaisesRegex(FileError, "byte limit"):
            clean_file(source, dry_run=True, recipe=rule, json_values=True, max_output_bytes=30)
        result = clean_file(source, dry_run=True, recipe=rule, json_values=True, max_output_bytes=45)
        self.assertEqual(result.bytes_written, 45)

    def test_plain_bounded_output_and_utf8_diagnostic(self):
        from textclinic.recipes import LiteralRule, Recipe
        source = self.put("source.txt", "xx")
        rule = Recipe(rules=(LiteralRule("x", "abcd"),))
        with self.assertRaisesRegex(FileError, "output limit"):
            clean_file(source, dry_run=True, recipe=rule, max_output_bytes=7)
        bad_rule = Recipe(rules=(LiteralRule("x", "\ud800"),))
        with self.assertRaisesRegex(FileError, "strict UTF-8"):
            clean_file(source, dry_run=True, recipe=bad_rule)
        source = self.put("source.csv", "name\nx\n")
        with self.assertRaisesRegex(FileError, "strict UTF-8"):
            clean_file(source, dry_run=True, recipe=bad_rule, csv_columns=["name"])

    def test_output_budget_for_plain_unicode_bytes(self):
        from textclinic.recipes import LiteralRule, Recipe
        source = self.put("source.txt", "x")
        recipe = Recipe(rules=(LiteralRule("x", "😀😀"),))
        with self.assertRaisesRegex(FileError, "byte limit"):
            clean_file(source, dry_run=True, recipe=recipe, max_output_bytes=7)
        result = clean_file(source, dry_run=True, recipe=recipe, max_output_bytes=8)
        self.assertEqual(result.bytes_written, 8)


    def test_windows_path_and_descriptor_ctime_can_differ(self):
        source = self.put("untouched.txt", "unchanged")
        path, info = _source(source)
        # Model CPython's documented Windows lstat/fstat ctime divergence,
        # keeping the real local file identifier and other metadata equal.
        opened = SimpleNamespace(
            st_mode=info.st_mode, st_dev=info.st_dev, st_ino=info.st_ino,
            st_size=info.st_size, st_mtime_ns=info.st_mtime_ns,
            st_ctime_ns=info.st_ctime_ns + 100,
            st_nlink=info.st_nlink,
            st_birthtime_ns=getattr(info, "st_birthtime_ns", None),
        )
        with patch("textclinic.files._WINDOWS", True):
            with patch("textclinic.files.os.fstat", return_value=opened):
                with _open_source(path, info) as stream:
                    self.assertEqual(stream.read(), b"unchanged")

    def test_windows_opened_match_still_requires_real_identity(self):
        fields = dict(st_dev=11, st_ino=29, st_size=8, st_mtime_ns=1010,
                      st_ctime_ns=1000, st_birthtime_ns=1000,
                      st_mode=stat.S_IFREG | 0o600, st_nlink=1)
        by_path = SimpleNamespace(**fields)
        by_fd = SimpleNamespace(**{**fields, "st_ctime_ns": 1200})
        with patch("textclinic.files._WINDOWS", True):
            self.assertTrue(_opened_matches(by_path, by_fd))
            for field, value in (("st_dev", 12), ("st_ino", 30),
                                 ("st_ino", 0), ("st_size", 9),
                                 ("st_mtime_ns", 1011), ("st_birthtime_ns", 1001)):
                with self.subTest(field=field, value=value):
                    other = SimpleNamespace(**{**vars(by_fd), field: value})
                    self.assertFalse(_opened_matches(by_path, other))
            del by_path.st_birthtime_ns
            del by_fd.st_birthtime_ns
            self.assertTrue(_opened_matches(by_path, by_fd))
            by_path.st_ino = by_fd.st_ino = 0
            self.assertFalse(_opened_matches(by_path, by_fd))
        with patch("textclinic.files._WINDOWS", False):
            self.assertFalse(_opened_matches(by_path, by_fd))  # POSIX ctime retained.

    def test_same_api_path_checks_still_detect_metadata_and_link_changes(self):
        source = self.put("snapshot.txt", "untouched")
        path, info = _source(source)
        fields = dict(st_dev=info.st_dev, st_ino=info.st_ino,
                      st_size=info.st_size, st_mtime_ns=info.st_mtime_ns,
                      st_ctime_ns=info.st_ctime_ns, st_mode=info.st_mode,
                      st_nlink=info.st_nlink)
        for field, value in (("st_ctime_ns", info.st_ctime_ns + 100),
                             ("st_nlink", info.st_nlink + 1)):
            newer = SimpleNamespace(**{**fields, field: value})
            with patch("textclinic.files._check_path", return_value=newer):
                with self.assertRaisesRegex(FileError, "source changed"):
                    _unchanged(path, info)
