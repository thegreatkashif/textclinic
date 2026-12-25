"""Exercise the CSV example against the installed TextClinic package."""
import csv
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "clean_csv_labels.py"


class CSVExampleTests(unittest.TestCase):
    def run_example(self, raw: bytes, column="label"):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "sample.csv"
            source.write_bytes(raw)
            result = subprocess.run(
                [sys.executable, str(EXAMPLE), str(source), column],
                capture_output=True, check=False,
            )
            self.assertEqual(source.read_bytes(), raw)
            return result

    def test_changes_only_selected_column(self):
        header = ["id", "label", "note"]
        rows = [
            ["A\u200b1", "in\u200bvoice", "👩\u200d💻, quoted\r\nline"],
            ["B2", "می\u200cروم", "nested \"quote\""],
            ["C3", "\ufefflabel\r\nwith\u200b newline", "do\u200bnot change"],
        ]
        csv_text = io.StringIO(newline="")
        csv.writer(csv_text).writerows([header, *rows])
        raw = csv_text.getvalue().encode("utf-8-sig")

        result = self.run_example(raw)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr.strip(), b"Changed rows: 2")
        output = list(csv.reader(io.StringIO(result.stdout.decode("utf-8"), newline="")))
        rows[0][1] = "invoice"
        rows[2][1] = "\ufefflabel\r\nwith newline"
        self.assertEqual(output, [header, *rows])

    def test_rejects_missing_or_duplicate_column(self):
        for raw in (b"id,name\na1,foo\n", b"id,label,label\na,b,c\n"):
            with self.subTest(raw=raw):
                result = self.run_example(raw)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, b"")
                self.assertIn(b"exactly one", result.stderr)

    def test_rejects_bad_record(self):
        for raw in (b"id,label\na1\n", b'id,label\na1,"unterminated'):
            with self.subTest(raw=raw):
                result = self.run_example(raw)
                self.assertEqual(result.returncode, 2)
                self.assertIn(b"CSV cleanup failed", result.stderr)


if __name__ == "__main__":
    unittest.main()
