"""Conservative inspection and explicit transformations of Unicode text."""
from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
import re
import unicodedata
from typing import Literal

Severity = Literal["info", "warning"]

_BIDI = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
_JOINERS = frozenset("\u200c\u200d")
_SPECIAL_SPACES = frozenset("\u00a0\u2007\u202f")


@dataclass(frozen=True)
class Finding:
    """Position in the original Python string; columns count code points."""

    offset: int
    line: int
    column: int
    codepoint: str
    name: str
    kind: str
    severity: Severity


@dataclass(frozen=True)
class ScanReport:
    findings: tuple[Finding, ...]
    total: int
    warnings: int
    counts: dict[str, int]
    unicode_version: str

    @property
    def truncated(self) -> bool:
        return self.total > len(self.findings)


@dataclass(frozen=True)
class CleanOptions:
    """Only leading BOM removal and line-ending normalization are default."""

    normalize_newlines: bool = True
    remove_leading_bom: bool = True
    normalize_nfc: bool = False
    replace_nonbreaking_spaces: bool = False
    remove_zero_width_space: bool = False
    remove_controls: bool = False
    remove_bidi_controls: bool = False
    trim_line_endings: bool = False


@dataclass(frozen=True)
class Change:
    operation: str
    count: int


@dataclass(frozen=True)
class CleanReport:
    text: str
    changes: tuple[Change, ...]

    @property
    def changed(self) -> bool:
        return bool(self.changes)


def _is_control(char: str) -> bool:
    return unicodedata.category(char) == "Cc" and char not in "\t\n\r"


def _classify(char: str, offset: int) -> tuple[str, Severity] | None:
    if char == "\ufeff":
        return ("leading-bom" if offset == 0 else "embedded-bom", "warning")
    if char == "\r":
        return ("non-lf-newline", "info")
    if char in _SPECIAL_SPACES:
        return ("nonbreaking-space", "info")
    if char == "\u200b":
        return ("zero-width-space", "warning")
    if char in _JOINERS:
        return ("joiner", "info")
    if char in _BIDI:
        return ("bidi-control", "warning")
    if char == "\u00ad":
        return ("soft-hyphen", "info")
    if char == "\u2060":
        return ("word-joiner", "info")
    if char in "\u2028\u2029":
        return ("unicode-line-separator", "info")
    if char == "\ufffd":
        return ("replacement-character", "warning")
    if _is_control(char):
        return ("control-character", "warning")
    if unicodedata.category(char) == "Cs":
        return ("unpaired-surrogate", "warning")
    return None


def scan(text: str, *, max_findings: int | None = 1000) -> ScanReport:
    """Find potentially surprising characters, without changing the input.

    Counts cover the full string, even when findings are truncated. Positions
    use one-based line/column and zero-based code-point offsets. CRLF counts as
    a single newline; lone CR, LF and Unicode LS/PS also start new lines.
    No finding implies that a character is malicious or unnecessary.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    return scan_chunks((text,), max_findings=max_findings)


def _characters(chunks: Iterable[str]) -> Iterator[str]:
    for chunk in chunks:
        if not isinstance(chunk, str):
            raise TypeError("each chunk must be a str")
        yield from chunk


def scan_chunks(
    chunks: Iterable[str], *, max_findings: int | None = 1000
) -> ScanReport:
    """Scan an iterable of decoded text chunks as one continuous string.

    Chunks are consumed once; empty chunks are allowed. Positions and CRLF
    handling are identical to scan() on the joined input, but the complete
    input is never retained. Memory is bounded by the retained findings and
    the supplied chunk size. A limit of None can retain every finding.
    """
    if max_findings is not None and (
        isinstance(max_findings, bool)
        or not isinstance(max_findings, int)
        or max_findings < 0
    ):
        raise ValueError("max_findings must be a nonnegative integer or None")
    items: list[Finding] = []
    counts: Counter[str] = Counter()
    warnings = 0
    line = column = 1
    previous_cr = False
    for offset, char in enumerate(_characters(chunks)):
        classification = _classify(char, offset)
        if classification is not None:
            kind, severity = classification
            counts[kind] += 1
            warnings += severity == "warning"
            if max_findings is None or len(items) < max_findings:
                items.append(Finding(
                    offset, line, column, f"U+{ord(char):04X}",
                    unicodedata.name(char, "UNNAMED"), kind, severity,
                ))
        if char == "\r":
            line += 1
            column = 1
            previous_cr = True
        elif char == "\n":
            if not previous_cr:
                line += 1
            column = 1
            previous_cr = False
        elif char in "\u2028\u2029":
            line += 1
            column = 1
            previous_cr = False
        else:
            column += 1
            previous_cr = False
    return ScanReport(
        tuple(items), sum(counts.values()), warnings,
        dict(sorted(counts.items())), unicodedata.unidata_version,
    )


def clean(text: str, options: CleanOptions | None = None) -> CleanReport:
    """Return a transformed copy and counts per enabled operation.

    Never strips joiners, combining marks, emoji variation selectors, or
    non-ASCII letters. Optional transformations may change meaning; use only
    when appropriate for the particular document.
    """
    if not isinstance(text, str):
        raise TypeError("text must be a str")
    if options is None:
        options = CleanOptions()
    if not isinstance(options, CleanOptions):
        raise TypeError("options must be CleanOptions")
    changes: list[Change] = []

    def record(operation: str, count: int) -> None:
        if count:
            changes.append(Change(operation, count))

    if options.remove_leading_bom:
        # Remove the entire leading run to make cleaning idempotent.
        stripped = text.lstrip("\ufeff")
        record("remove-leading-bom", len(text) - len(stripped))
        text = stripped
    if options.normalize_newlines:
        count = text.count("\r")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        record("normalize-newlines", count)
    if options.replace_nonbreaking_spaces:
        count = sum(ch in _SPECIAL_SPACES for ch in text)
        text = "".join(" " if ch in _SPECIAL_SPACES else ch for ch in text)
        record("replace-nonbreaking-spaces", count)
    if options.remove_zero_width_space:
        count = text.count("\u200b")
        text = text.replace("\u200b", "")
        record("remove-zero-width-space", count)
    if options.remove_controls:
        filtered = "".join(ch for ch in text if not _is_control(ch))
        record("remove-controls", len(text) - len(filtered))
        text = filtered
    if options.remove_bidi_controls:
        filtered = "".join(ch for ch in text if ch not in _BIDI)
        record("remove-bidi-controls", len(text) - len(filtered))
        text = filtered
    if options.trim_line_endings:
        trimmed = re.sub(r"(?<![ \t])[ \t]+(?=\r\n|\r|\n|\Z)", "", text)
        record("trim-line-endings", len(text) - len(trimmed))
        text = trimmed
    if options.normalize_nfc:
        normalized = unicodedata.normalize("NFC", text)
        record("normalize-nfc", int(normalized != text))
        text = normalized
    return CleanReport(text, tuple(changes))
