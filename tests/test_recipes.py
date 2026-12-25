import unittest
from dataclasses import replace

from textclinic import Change, CleanOptions
from textclinic.recipes import (
    DEFAULT_MAX_OUTPUT_CHARS, PRESET_NAMES, LiteralRule, PreviewReport, Recipe, get_preset, preview,
    repair_mojibake,
)


class RecipeTests(unittest.TestCase):
    def test_presets_are_explicit_and_keep_joiners(self):
        text = "\ufeffe\u0301\u00a0می\u200cروم 👩\u200d💻\r\n"
        expected = {
            "safe": "e\u0301\u00a0می\u200cروم 👩\u200d💻\n",
            "unicode": "é\u00a0می\u200cروم 👩\u200d💻\n",
            "plain-text": "é می\u200cروم 👩\u200d💻\n",
        }
        self.assertEqual(tuple(expected), PRESET_NAMES)
        for name, result in expected.items():
            with self.subTest(name=name):
                report = preview(text, get_preset(name))
                self.assertEqual(report.text, result)
                self.assertEqual(report.original, text)
                self.assertTrue(report.changed)
                self.assertFalse(get_preset(name).repair_mojibake)

    def test_literal_rules_are_ordered_and_case_sensitive(self):
        recipe = Recipe(rules=(LiteralRule("a.b", "x"), LiteralRule("x", "y"),
                               LiteralRule("y", "y"), LiteralRule("Z", "")))
        report = preview("a.b a.b A.B Z", recipe)
        self.assertEqual(report, PreviewReport(
            "a.b a.b A.B Z", "y y A.B ",
            (Change("literal-rule-1", 2), Change("literal-rule-2", 2),
             Change("literal-rule-4", 1)),
        ))

    def test_changed_depends_on_final_text(self):
        report = preview("a", Recipe(rules=(LiteralRule("a", "b"), LiteralRule("b", "a"))))
        self.assertFalse(report.changed)
        self.assertEqual(len(report.changes), 2)

    def test_mojibake_is_opt_in_and_reversible(self):
        for expected in ("Café", "It’s fine!", "Emoji: 😀"):
            for encoding in ("latin-1", "cp1252"):
                with self.subTest(expected=expected, encoding=encoding):
                    corrupted = expected.encode("utf-8").decode(encoding)
                    self.assertEqual(preview(corrupted).text, corrupted)
                    report = preview(corrupted, replace(get_preset("safe"), repair_mojibake=True))
                    self.assertEqual(report.text, expected)
                    self.assertEqual(report.original, corrupted)
                    self.assertEqual(report.changes, (Change("repair-mojibake", 1),))
                    self.assertEqual(repair_mojibake(expected).text, expected)
                    self.assertEqual(report.text.encode("utf-8").decode(encoding), corrupted)

    def test_ambiguous_or_lost_text_is_not_repaired(self):
        examples = (
            "Café", "Ã©", "a Ã x", "CafÃ© می\u200cروم 👩\u200d💻",
            "CafÃ©\ufffd", "CafÃƒÂ©", "CafÃ©\ud800",
            "a " + "\u202e".encode("utf-8").decode("latin-1") + " Café",
            "a" + "\u0080".encode("utf-8").decode("latin-1") + " CafÃ©",
        )
        for text in examples:
            with self.subTest(text=repr(text)):
                report = repair_mojibake(text)
                self.assertEqual(report.text, text)
                self.assertEqual(report.changes, ())

    def test_repair_precedes_normalization_and_custom_rules(self):
        raw = "Cafe\u0301\u00a0a".encode("utf-8").decode("latin-1") + "\r\n"
        report = preview(raw, replace(get_preset("plain-text"), repair_mojibake=True,
                                     rules=(LiteralRule("Café", "coffee"),)))
        self.assertEqual(report.text, "coffee a\n")
        self.assertEqual(report.changes, (
            Change("repair-mojibake", 1), Change("normalize-newlines", 1),
            Change("replace-nonbreaking-spaces", 1), Change("normalize-nfc", 1),
            Change("literal-rule-1", 1),
        ))

    def test_validation_and_noop(self):
        with self.assertRaises(ValueError):
            get_preset("unknown")
        with self.assertRaises(ValueError):
            LiteralRule("", "x")
        with self.assertRaises(TypeError):
            LiteralRule(None, "x")
        with self.assertRaises(TypeError):
            Recipe(options=None)
        with self.assertRaises(TypeError):
            Recipe(repair_mojibake=1)
        with self.assertRaises(TypeError):
            Recipe(rules=["x"])
        with self.assertRaises(TypeError):
            preview(None)
        with self.assertRaises(TypeError):
            preview("a", CleanOptions())
        self.assertFalse(preview("unchanged").changed)


    def test_output_cap_rejects_before_literal_allocation(self):
        class GuardedText(str):
            def replace(self, *args):
                raise AssertionError("oversized literal replacement must not run")

        recipe = Recipe(
            options=CleanOptions(normalize_newlines=False, remove_leading_bom=False),
            rules=(LiteralRule("a", "aaaa"),),
        )
        raw = GuardedText("aa")
        with self.assertRaisesRegex(ValueError, "literal-rule-1 exceeds max_output_chars"):
            preview(raw, recipe, max_output_chars=7)
        self.assertEqual(raw, "aa")

    def test_output_cap_applies_to_each_intermediate_rule(self):
        recipe = Recipe(rules=(LiteralRule("a", "aa"), LiteralRule("a", "aa"),
                               LiteralRule("a", "aa"), LiteralRule("a", "")))
        raw = "aa"
        with self.assertRaisesRegex(ValueError, "literal-rule-3"):
            preview(raw, recipe, max_output_chars=8)
        self.assertEqual(raw, "aa")
        self.assertEqual(preview(raw, recipe, max_output_chars=16).text, "")

    def test_output_cap_boundary_and_noop(self):
        self.assertEqual(DEFAULT_MAX_OUTPUT_CHARS, 16 * 1024 * 1024)
        recipe = Recipe(rules=(LiteralRule("aa", "bbb"),))
        self.assertEqual(preview("aaaa", recipe, max_output_chars=6).text, "bbbbbb")
        with self.assertRaisesRegex(ValueError, "literal-rule-1"):
            preview("aaaa", recipe, max_output_chars=5)
        self.assertEqual(preview("", max_output_chars=0).text, "")
        with self.assertRaisesRegex(ValueError, "input"):
            preview("a", max_output_chars=0)
        with self.assertRaisesRegex(ValueError, "input"):
            preview("aa", Recipe(rules=(LiteralRule("a", ""),)), max_output_chars=1)
        for limit in (True, -1, 3.5, None, "8"):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                preview("a", max_output_chars=limit)

    def test_nfc_expansion_checked(self):
        # U+0344 canonically decomposes into two combining marks under NFC.
        with self.assertRaisesRegex(ValueError, "core cleanup"):
            preview("\u0344", get_preset("unicode"), max_output_chars=1)
        self.assertEqual(preview("\u0344", get_preset("unicode"), max_output_chars=2).text,
                         "\u0308\u0301")
