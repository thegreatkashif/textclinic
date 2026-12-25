"""Named, explicit cleaning recipes and previews, with no I/O.

Mojibake repair is a constrained opt-in heuristic, not an encoding detector.
It cannot distinguish every intentional sequence from corrupted text, nor
reconstruct text already lost to replacement characters.
"""
from __future__ import annotations

from dataclasses import dataclass
import unicodedata

from .core import Change, CleanOptions, CleanReport, clean


@dataclass(frozen=True)
class LiteralRule:
    """One case-sensitive literal substitution; an empty replacement deletes."""

    old: str
    new: str

    def __post_init__(self) -> None:
        if not isinstance(self.old, str) or not isinstance(self.new, str):
            raise TypeError("literal rule old/new must be strings")
        if not self.old:
            raise ValueError("literal rule old must not be empty")


@dataclass(frozen=True)
class Recipe:
    """An immutable, explicit cleaning configuration.

    Repair, if enabled, precedes core cleanup. Literal rules run afterwards,
    sequentially in the given order; one rule can affect later rules.
    """

    options: CleanOptions = CleanOptions()
    repair_mojibake: bool = False
    rules: tuple[LiteralRule, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.options, CleanOptions):
            raise TypeError("options must be CleanOptions")
        if not isinstance(self.repair_mojibake, bool):
            raise TypeError("repair_mojibake must be a bool")
        if not isinstance(self.rules, tuple) or not all(
            isinstance(rule, LiteralRule) for rule in self.rules
        ):
            raise TypeError("rules must be a tuple of LiteralRule values")


@dataclass(frozen=True)
class PreviewReport:
    """Original and proposed strings; no changes are made to the input.

    Counts are per operation, in execution order. Core NFC normalization and
    reversible mojibake repair each count as one operation on the whole text.
    Each literal rule reports its own non-overlapping occurrence count.
    """

    original: str
    text: str
    changes: tuple[Change, ...]

    @property
    def changed(self) -> bool:
        return self.original != self.text


_PRESETS = {
    "safe": Recipe(),
    "unicode": Recipe(CleanOptions(normalize_nfc=True)),
    "plain-text": Recipe(CleanOptions(
        normalize_nfc=True, replace_nonbreaking_spaces=True,
    )),
}
PRESET_NAMES = tuple(_PRESETS)
DEFAULT_MAX_OUTPUT_CHARS = 16 * 1024 * 1024


def get_preset(name: str) -> Recipe:
    """Return an immutable named preset; unknown names fail explicitly."""
    try:
        return _PRESETS[name]
    except KeyError:
        raise ValueError(f"unknown preset {name!r}; choose from {', '.join(PRESET_NAMES)}") from None


# Typical leading characters of mis-decoded UTF-8 for Latin accents,
# punctuation and emoji. These markers alone are not sufficient evidence.
_MOJIBAKE_MARKERS = frozenset("ÃÂâð")
_ALLOWED_FORMAT = frozenset("\u200c\u200d")


def repair_mojibake(text: str) -> CleanReport:
    """Try a single reversible Latin-1/Windows-1252-to-UTF-8 repair.

    The entire string must encode in an eligible legacy encoding and decode
    strictly as UTF-8, preserving every byte on an exact reverse conversion.
    Require a typical corruption marker and ASCII alphanumeric context.
    Mixed valid Unicode, isolated fragments, competing candidates, replacement
    characters, and output with remaining markers or unsafe control/format
    characters are left alone. Intended literal marker sequences can still
    resemble corruption: preview before accepting the result.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    unchanged = CleanReport(text, ())
    if (
        "\ufffd" in text
        or not any(ch in _MOJIBAKE_MARKERS for ch in text)
        or not any(ch.isascii() and ch.isalnum() for ch in text)
    ):
        return unchanged

    candidates: set[str] = set()
    for encoding in ("latin-1", "cp1252"):
        try:
            decoded = text.encode(encoding, errors="strict").decode("utf-8", errors="strict")
            if decoded.encode("utf-8").decode(encoding, errors="strict") == text:
                candidates.add(decoded)
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue

    if len(candidates) != 1:
        return unchanged
    candidate = candidates.pop()
    if candidate == text or any(ch in _MOJIBAKE_MARKERS or ch == "\ufffd" for ch in candidate):
        return unchanged
    if any(
        (unicodedata.category(ch) in {"Cc", "Cs"} and ch not in "\t\r\n")
        or (unicodedata.category(ch) == "Cf" and ch not in _ALLOWED_FORMAT)
        for ch in candidate
    ):
        return unchanged
    return CleanReport(candidate, (Change("repair-mojibake", 1),))


def preview(
    text: str,
    recipe: Recipe | None = None,
    *,
    max_output_chars: int = DEFAULT_MAX_OUTPUT_CHARS,
) -> PreviewReport:
    """Compute a proposed copy without I/O.

    The input and each intermediate result must fit max_output_chars Unicode
    code points. Literal rule output lengths are checked before replacement
    allocation. NFC can temporarily expand the bounded input by a finite
    Unicode decomposition factor; the result is checked immediately after
    core cleanup. API callers may explicitly choose a different limit.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if isinstance(max_output_chars, bool) or not isinstance(max_output_chars, int) or max_output_chars < 0:
        raise ValueError("max_output_chars must be a nonnegative integer")

    def check_length(length: int, stage: str) -> None:
        if length > max_output_chars:
            raise ValueError(f"{stage} exceeds max_output_chars ({max_output_chars})")

    check_length(len(text), "input")
    if recipe is None:
        recipe = get_preset("safe")
    if not isinstance(recipe, Recipe):
        raise TypeError("recipe must be Recipe")
    original = text
    changes: list[Change] = []
    if recipe.repair_mojibake:
        repaired = repair_mojibake(text)
        text = repaired.text
        check_length(len(text), "repair-mojibake")
        changes.extend(repaired.changes)
    cleaned = clean(text, recipe.options)
    text = cleaned.text
    check_length(len(text), "core cleanup")
    changes.extend(cleaned.changes)
    for index, rule in enumerate(recipe.rules, start=1):
        if rule.old == rule.new:
            continue
        count = text.count(rule.old)
        if count:
            new_length = len(text) + count * (len(rule.new) - len(rule.old))
            check_length(new_length, f"literal-rule-{index}")
            text = text.replace(rule.old, rule.new)
            changes.append(Change(f"literal-rule-{index}", count))
    return PreviewReport(original, text, tuple(changes))
