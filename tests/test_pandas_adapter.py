import os
from pathlib import Path
import subprocess
import sys
import unittest

from textclinic import CleanOptions
from textclinic.pandas_adapter import clean_dataframe, scan_dataframe

try:
    import pandas as pd
except ImportError:
    pd = None


class OptionalDependencyTests(unittest.TestCase):
    def test_module_import_and_help_without_pandas(self):
        source = Path(__file__).resolve().parents[1] / "src"
        result = subprocess.run(
            [sys.executable, "-S", "-c", """
import sys
from textclinic import scan
from textclinic.pandas_adapter import scan_dataframe, clean_dataframe
assert 'pandas' not in sys.modules
assert scan('ordinary text').total == 0
for func in (scan_dataframe, clean_dataframe):
    try:
        func(object(), columns=[])
    except ImportError as exc:
        assert 'pandas is optional' in str(exc)
    else:
        raise AssertionError('pandas unexpectedly available')
"""],
            env={**os.environ, "PYTHONPATH": str(source)},
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)


@unittest.skipIf(pd is None, "optional pandas dependency is not installed")
class PandasAdapterTests(unittest.TestCase):
    def test_mixed_values_index_and_unselected_columns_preserved(self):
        frame = pd.DataFrame({
            "notes": ["in\u200bvoice", None, pd.NA, 42, float("nan"), "می\u200cروم 👩\u200d💻"],
            "other": ["\u200b"] * 6,
        }, index=["same", "same", "a", "b", "c", "d"])
        before = frame.copy(deep=True)
        findings = scan_dataframe(frame, columns=["notes"])
        self.assertEqual([cell.row_position for cell in findings], [0, 5])
        self.assertEqual(findings[0].index_label, "same")
        self.assertEqual(findings[0].column_label, "notes")
        self.assertEqual(findings[0].report.total, 1)
        self.assertEqual(findings[1].report.total, 2)
        normalized = clean_dataframe(
            frame, columns=["notes"],
            options=CleanOptions(remove_zero_width_space=True),
        )
        self.assertEqual(normalized.iat[0, 0], "invoice")
        self.assertIsNone(normalized.iat[1, 0])
        self.assertIs(normalized.iat[2, 0], pd.NA)
        self.assertEqual(normalized.iat[3, 0], 42)
        self.assertTrue(pd.isna(normalized.iat[4, 0]))
        self.assertEqual(normalized.iat[5, 0], "می\u200cروم 👩\u200d💻")
        pd.testing.assert_frame_equal(frame, before)
        pd.testing.assert_series_equal(normalized["other"], frame["other"])
        pd.testing.assert_index_equal(normalized.index, frame.index)

    def test_nullable_string_dtype_and_truncation(self):
        frame = pd.DataFrame({
            "x": pd.Series(["\u200b\u200b", pd.NA, "clean"], dtype="string")
        })
        findings = scan_dataframe(frame, columns=["x"], max_findings=0)
        self.assertEqual(len(findings), 1)
        self.assertTrue(findings[0].report.truncated)
        self.assertEqual(findings[0].report.total, 2)
        result = clean_dataframe(frame, columns=["x"], options=CleanOptions(remove_zero_width_space=True))
        self.assertEqual(result["x"].dtype, frame["x"].dtype)
        self.assertEqual(result.iat[0, 0], "")
        self.assertIs(result.iat[1, 0], pd.NA)

    def test_exact_column_selection_and_no_mutation_on_errors(self):
        frame = pd.DataFrame([["x\u200b", "y\u200b"]], columns=["dup", "dup"])
        before = frame.copy(deep=True)
        for adapter in (scan_dataframe, clean_dataframe):
            with self.assertRaises(ValueError):
                adapter(frame, columns=["dup"])
            with self.assertRaises(KeyError):
                adapter(frame, columns=["unknown"])
            with self.assertRaises(TypeError):
                adapter(frame, columns="dup")
        pd.testing.assert_frame_equal(frame, before)
        unique = pd.DataFrame({"x": ["\u200b"]})
        with self.assertRaises(ValueError):
            clean_dataframe(unique, columns=["x", "x"])
        self.assertEqual(scan_dataframe(unique, columns=[]), ())
        pd.testing.assert_frame_equal(clean_dataframe(unique, columns=[]), unique)

    def test_categorical_dtype_conflict_leaves_input_intact(self):
        frame = pd.DataFrame({"x": pd.Categorical(["a\u200b", None])})
        before = frame.copy(deep=True)
        self.assertEqual(scan_dataframe(frame, columns=["x"])[0].report.total, 1)
        with self.assertRaises(TypeError):
            clean_dataframe(frame, columns=["x"], options=CleanOptions(remove_zero_width_space=True))
        pd.testing.assert_frame_equal(frame, before)

    def test_multiindex_labels_and_empty_input_validation(self):
        frame = pd.DataFrame([["\u200b", "a"]], columns=pd.MultiIndex.from_tuples([("a", 1), ("a", 2)]))
        self.assertEqual(scan_dataframe(frame, columns=[("a", 1)])[0].column_label, ("a", 1))
        with self.assertRaises(ValueError):
            scan_dataframe(frame, columns=["a"])
        with self.assertRaises(ValueError):
            scan_dataframe(frame.iloc[:0], columns=[], max_findings=-1)
        with self.assertRaises(TypeError):
            clean_dataframe(frame.iloc[:0], columns=[], options="bad")
