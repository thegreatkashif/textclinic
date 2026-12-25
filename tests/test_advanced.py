"""Tests for optional, advisory Unicode inspection."""
import unittest

from textclinic import scan
from textclinic.advanced import UNICODE_SECURITY_DATA_VERSION, scan_advanced


class AdvancedScanTests(unittest.TestCase):
    def test_official_data_version_and_mixed_token(self):
        # Synthetic characters, not a real user, hostname or identifier.
        report = scan_advanced("A\u0391")
        self.assertEqual(UNICODE_SECURITY_DATA_VERSION, "16.0.0")
        self.assertEqual(report.counts, {
            "mixed-script": 1,
            "possible-confusable": 1,
        })
        self.assertEqual(report.warnings, 2)
        self.assertEqual(
            [(f.offset, f.line, f.column, f.codepoint) for f in report.findings],
            [(1, 1, 2, "U+0391"), (1, 1, 2, "U+0391")],
        )
        self.assertTrue(all(f.severity == "warning" for f in report.findings))

    def test_cyrillic_and_combining_mark(self):
        report = scan_advanced("A\u0301\u0410")
        self.assertEqual(report.counts, {
            "mixed-script": 1, "possible-confusable": 1,
        })
        self.assertEqual([f.column for f in report.findings], [3, 3])

    def test_mixed_without_supported_confusable(self):
        report = scan_advanced("A\u03c9")
        self.assertEqual(report.counts, {"mixed-script": 1})

    def test_foreign_letter_before_latin(self):
        report = scan_advanced("\u0410A")
        self.assertEqual(
            [(f.offset, f.kind) for f in report.findings],
            [(0, "possible-confusable"), (1, "mixed-script")],
        )

    def test_ordinary_multilingual_sentences(self):
        text = "café São Paulo Ελληνικά кириллица فارسی 日本語 A 😀"
        self.assertEqual(scan_advanced(text), scan(text))
        self.assertEqual(scan_advanced("A-\u0391").total, 0)

    def test_known_script_subset_only(self):
        self.assertEqual(scan_advanced("A漢\u0391").total, 0)

    def test_common_mojibake_patterns(self):
        for original in ("é", "£", "’", "😀"):
            for codec in ("latin1", "cp1252"):
                try:
                    broken = original.encode("utf-8").decode(codec)
                except UnicodeDecodeError:
                    continue
                with self.subTest(original=original, codec=codec):
                    report = scan_advanced(":" + broken)
                    findings = [
                        f for f in report.findings
                        if f.kind == "possible-mojibake"
                    ]
                    self.assertEqual(len(findings), 1)
                    self.assertEqual((findings[0].offset, findings[0].column), (1, 2))

    def test_valid_standalone_accents_and_incomplete_sequences(self):
        for text in ("Ã", "Â", "â", "ð", "Ão", "café", "Ângela", "ðo"):
            with self.subTest(text=text):
                self.assertEqual(scan_advanced(text).total, 0)

    def test_positions_match_core_with_every_supported_line_end(self):
        text = "\r\nA\u0391\r\n\u00c3\u00a9\u2028\u061c\r\u200b\u2029"
        report = scan_advanced(text)
        core_report = scan(text)
        self.assertEqual(
            [f for f in report.findings if f.kind in core_report.counts],
            list(core_report.findings),
        )
        self.assertEqual(
            [(f.line, f.column) for f in report.findings
             if f.kind == "possible-mojibake"],
            [(3, 1)],
        )

    def test_truncation_preserves_counts_and_order(self):
        text = "\u0410A\u200b\u00c3\u00a9\rA\u0391" * 20
        full = scan_advanced(text, max_findings=None)
        self.assertEqual(full.total, len(full.findings))
        self.assertEqual(full.findings, tuple(sorted(
            full.findings, key=lambda f: (f.offset, f.kind)
        )))
        for limit in (0, 1, 2, 3, 17, 1000):
            with self.subTest(limit=limit):
                report = scan_advanced(text, max_findings=limit)
                self.assertEqual(report.findings, full.findings[:limit])
                self.assertEqual(report.counts, full.counts)
                self.assertEqual(report.total, full.total)
                self.assertEqual(report.warnings, full.warnings)
                self.assertEqual(report.truncated, full.total > limit)

    def test_types_and_invalid_limit_match_core(self):
        for invalid in (-1, True, 1.2, "1"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    scan_advanced("", max_findings=invalid)
        with self.assertRaises(TypeError):
            scan_advanced(b"A")


if __name__ == "__main__":
    unittest.main()
