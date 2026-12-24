import unittest

from textclinic import CleanOptions, clean, scan, scan_chunks


class ScanTests(unittest.TestCase):
    def test_empty(self):
        report = scan("")
        self.assertEqual(report.total, 0)
        self.assertEqual(report.warnings, 0)
        self.assertFalse(report.truncated)

    def test_plain_multilingual(self):
        report = scan("سلام دنیا नमस्ते 世界 Hello café")
        self.assertEqual(report.total, 0)

    def test_bom(self):
        report = scan("\ufeffa\ufeff")
        self.assertEqual(report.counts, {"embedded-bom": 1, "leading-bom": 1})
        self.assertEqual(report.warnings, 2)

    def test_joiners_and_emoji(self):
        report = scan("می\u200cروم 👩\u200d💻")
        self.assertEqual(report.counts["joiner"], 2)
        self.assertEqual(report.warnings, 0)

    def test_invisibles(self):
        report = scan("\u200b\u202e\x00\ufffd\u00ad\u2060\u2028")
        self.assertEqual(report.total, 7)
        self.assertEqual(report.warnings, 4)
        self.assertEqual(report.findings[0].codepoint, "U+200B")

    def test_positions(self):
        report = scan("a\r\n👩\u200b\rb\u00a0\u2028c\x00")
        positions = [(f.kind, f.offset, f.line, f.column) for f in report.findings]
        self.assertEqual(positions, [
            ("non-lf-newline", 1, 1, 2),
            ("zero-width-space", 4, 2, 2),
            ("non-lf-newline", 5, 2, 3),
            ("nonbreaking-space", 7, 3, 2),
            ("unicode-line-separator", 8, 3, 3),
            ("control-character", 10, 4, 2),
        ])

    def test_limit_counts_unchanged(self):
        report = scan("\u200b" * 3000, max_findings=2)
        self.assertEqual(report.total, 3000)
        self.assertEqual(report.warnings, 3000)
        self.assertEqual(len(report.findings), 2)
        self.assertTrue(report.truncated)

    def test_zero_limit(self):
        report = scan("\u200b", max_findings=0)
        self.assertEqual(report.findings, ())
        self.assertEqual(report.total, 1)

    def test_unlimited(self):
        self.assertEqual(len(scan("\u200b"*1500, max_findings=None).findings), 1500)

    def test_invalid_limits(self):
        for value in (-1, True, "4", 1.5):
            with self.subTest(value=value), self.assertRaises(ValueError):
                scan("hi", max_findings=value)

    def test_surrogate(self):
        self.assertEqual(scan("\ud800").findings[0].kind, "unpaired-surrogate")

    def test_type(self):
        with self.assertRaises(TypeError):
            scan(b"bad")

    def test_streaming_matches_whole_text_at_every_split(self):
        text = "\ufeffa\r\n👩\u200d💻\u200b\rb\u00a0\u2028c\x00"
        for limit in (0, 2, None):
            expected = scan(text, max_findings=limit)
            for split in range(len(text) + 1):
                with self.subTest(split=split, limit=limit):
                    self.assertEqual(
                        scan_chunks(iter([text[:split], "", text[split:]]),
                                    max_findings=limit),
                        expected,
                    )

    def test_streaming_one_character_chunks(self):
        text = "\ufeffa\r\n\u200b\r\n\ufeff"
        self.assertEqual(scan_chunks(iter(text)), scan(text))

    def test_streaming_empty_and_generator(self):
        self.assertEqual(scan_chunks(iter(["", ""])), scan(""))
        report = scan_chunks(("\u200b" for _ in range(4000)), max_findings=1)
        self.assertEqual(report.total, 4000)
        self.assertEqual(report.warnings, 4000)
        self.assertEqual(len(report.findings), 1)
        self.assertTrue(report.truncated)

    def test_streaming_invalid_chunk(self):
        with self.assertRaises(TypeError):
            scan_chunks(iter(["a", b"not a string"]))

    def test_streaming_checks_limit_before_consuming(self):
        def chunks():
            raise AssertionError("invalid limit should not consume chunks")
            yield ""
        with self.assertRaises(ValueError):
            scan_chunks(chunks(), max_findings=-1)


class CleanTests(unittest.TestCase):
    def test_default(self):
        text = "\ufeff\ufeffhello\r\nworld\rسلام\n"
        report = clean(text)
        self.assertEqual(report.text, "hello\nworld\nسلام\n")
        self.assertEqual([(x.operation, x.count) for x in report.changes],
                         [("remove-leading-bom", 2), ("normalize-newlines", 2)])
        self.assertFalse(clean(report.text).changed)

    def test_default_preserves_semantics(self):
        text = "می\u200cروم 👩\u200d💻 ️\u202eabc\u202c\u00a0\u202f\u200b e\u0301\u00ad\u2060\ufeff"
        self.assertEqual(clean(text).text, text)

    def test_opt_in_spaces(self):
        report = clean("a\u00a0b\u202fc\u2007d", CleanOptions(replace_nonbreaking_spaces=True))
        self.assertEqual(report.text, "a b c d")
        self.assertEqual(report.changes[0].count, 3)

    def test_opt_in_nfc(self):
        self.assertEqual(clean("e\u0301", CleanOptions(normalize_nfc=True)).text, "é")
        self.assertEqual(clean("①", CleanOptions(normalize_nfc=True)).text, "①")

    def test_opt_in_zero_width_space(self):
        text = "a\u200bb\u200cc\u200dd"
        self.assertEqual(clean(text, CleanOptions(remove_zero_width_space=True)).text,
                         "ab\u200cc\u200dd")

    def test_opt_in_controls(self):
        text = "a\x00\x1b\x85b\t\n"
        self.assertEqual(clean(text, CleanOptions(remove_controls=True)).text, "ab\t\n")

    def test_opt_in_bidi(self):
        text = "a\u2066b\u2069\u200fc\u200d"
        self.assertEqual(clean(text, CleanOptions(remove_bidi_controls=True)).text, "abc\u200d")

    def test_trim_and_keep_crlf(self):
        text = "a \t\r\nb  \rc\t\nfoo   bar\t"
        report = clean(text, CleanOptions(normalize_newlines=False, trim_line_endings=True))
        self.assertEqual(report.text, "a\r\nb\rc\nfoo   bar")

    def test_keep_bom_and_newlines(self):
        text = "\ufeffa\r\nb\r"
        self.assertFalse(clean(text, CleanOptions(normalize_newlines=False, remove_leading_bom=False)).changed)

    def test_nfc_idempotent(self):
        opts = CleanOptions(normalize_nfc=True, replace_nonbreaking_spaces=True)
        result = clean("e\u0301\u00a0x\r\n", opts).text
        self.assertFalse(clean(result, opts).changed)

    def test_invalid_inputs(self):
        for text in (0, None, b"bad"):
            with self.assertRaises(TypeError):
                clean(text)
        with self.assertRaises(TypeError):
            clean("text", "bad")
