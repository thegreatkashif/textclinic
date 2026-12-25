"""Opt-in, offline Unicode inspection beyond :func:`textclinic.scan`.

The mixed-script checks use a pinned Unicode 16.0.0 Script-property and
UTS #39 confusables data subset. They are deliberately not a complete
implementation of UTS #39: only contiguous letters and combining marks
in Latin, Greek and Cyrillic are considered. Confusables checks only
consider Greek/Cyrillic characters with ASCII-letter skeletons in tokens
also containing Latin. Legitimate mixed-language text can be flagged;
single-script homographs, other scripts, digits and cross-token
confusables are outside this check.

The mojibake check flags common reversible UTF-8 byte patterns
misdecoded as Windows-1252 or Latin-1. It is only a heuristic: the
original encoding and intended content cannot be established from
already-decoded text. Neither check modifies text.
"""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from collections.abc import Iterator
from functools import lru_cache
from importlib.resources import files
import unicodedata

from .core import Finding, ScanReport, scan

UNICODE_SECURITY_DATA_VERSION = "16.0.0"
_Position = tuple[int, int, int, str]


@lru_cache(maxsize=1)
def _unicode_data() -> tuple[
    tuple[int, ...], tuple[tuple[int, str], ...], frozenset[int]
]:
    path = files("textclinic").joinpath(
        "data", f"advanced-unicode-{UNICODE_SECURITY_DATA_VERSION}.txt"
    )
    starts: list[int] = []
    ranges: list[tuple[int, str]] = []
    confusables: set[int] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or not line:
            continue
        parts = line.split(";")
        if parts[0] == "S":
            starts.append(int(parts[1], 16))
            ranges.append((int(parts[2], 16), parts[3]))
        elif parts[0] == "C":
            confusables.add(int(parts[1], 16))
    return tuple(starts), tuple(ranges), frozenset(confusables)


def _script(char: str, starts: tuple[int, ...],
            ranges: tuple[tuple[int, str], ...]) -> str | None:
    codepoint = ord(char)
    index = bisect_right(starts, codepoint) - 1
    if index >= 0 and codepoint <= ranges[index][0]:
        return ranges[index][1]
    return None


def _positions(text: str) -> Iterator[_Position]:
    line = column = 1
    previous_cr = False
    for offset, char in enumerate(text):
        yield offset, line, column, char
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


def _finding(position: _Position, kind: str) -> Finding:
    offset, line, column, char = position
    return Finding(
        offset, line, column, f"U+{ord(char):04X}",
        unicodedata.name(char, "UNNAMED"), kind, "warning",
    )


def _mixed_findings(text: str) -> Iterator[Finding]:
    starts, ranges, confusables = _unicode_data()
    first: dict[str, _Position] = {}
    first_confusable: _Position | None = None
    other_script = False

    def finish_token() -> Iterator[Finding]:
        if not other_script and len(first) >= 2:
            findings = [_finding(list(first.values())[1], "mixed-script")]
            if "Latin" in first and first_confusable is not None:
                findings.append(_finding(first_confusable, "possible-confusable"))
            yield from sorted(findings, key=lambda f: (f.offset, f.kind))

    for position in _positions(text):
        char = position[3]
        if char.isalpha():
            script = _script(char, starts, ranges)
            if script is None:
                other_script = True
            else:
                first.setdefault(script, position)
                if first_confusable is None and ord(char) in confusables:
                    first_confusable = position
        elif unicodedata.category(char).startswith("M"):
            # Combining marks may belong to the preceding letter/token.
            continue
        else:
            yield from finish_token()
            first.clear()
            first_confusable = None
            other_script = False
    yield from finish_token()


def _mojibake_findings(text: str) -> Iterator[Finding]:
    # Frequent UTF-8 lead bytes when interpreted through Western single-byte
    # encodings. Avoid flagging a standalone accented letter or punctuation.
    lengths = {"\u00c2": 2, "\u00c3": 2, "\u00e2": 3, "\u00f0": 4}
    skip_until = 0
    for position in _positions(text):
        offset, _, _, char = position
        length = lengths.get(char)
        if offset < skip_until or length is None:
            continue
        candidate = text[offset:offset + length]
        if len(candidate) != length:
            continue
        for encoding in ("cp1252", "latin1"):
            try:
                decoded = candidate.encode(encoding).decode("utf-8")
            except UnicodeError:
                continue
            if (len(decoded) == 1 and not decoded.isascii()
                    and not unicodedata.category(decoded).startswith("C")
                    and decoded != "\ufffd"):
                yield _finding(position, "possible-mojibake")
                skip_until = offset + length
                break


def scan_advanced(
    text: str, *, max_findings: int | None = 1000
) -> ScanReport:
    """Return the core findings plus advisory advanced warnings.

    Locations match core scan semantics, findings are ordered by original
    offset then kind, and the limit only truncates retained findings:
    totals and counts cover the entire text. `unicode_version` describes
    the runtime Unicode database used by the core scanner; the separately
    pinned advanced security data version is UNICODE_SECURITY_DATA_VERSION.
    See the module documentation for detection coverage and false positives.
    """
    base = scan(text, max_findings=max_findings)
    counts = Counter(base.counts)
    warnings = base.warnings
    retained = list(base.findings)
    for findings in (_mixed_findings(text), _mojibake_findings(text)):
        for index, finding in enumerate(findings):
            counts[finding.kind] += 1
            warnings += 1
            if max_findings is None or index < max_findings:
                retained.append(finding)
    retained.sort(key=lambda f: (f.offset, f.kind))
    if max_findings is not None:
        retained = retained[:max_findings]
    return ScanReport(
        tuple(retained), sum(counts.values()), warnings,
        dict(sorted(counts.items())), base.unicode_version,
    )
