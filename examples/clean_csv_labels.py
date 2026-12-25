"""Example: remove accidental U+200B from one CSV display-label column.

Usage: python examples/clean_csv_labels.py input.csv label > cleaned.csv
Redirect only to a different file. See examples/README.md for limitations.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
import sys
from typing import TextIO

from textclinic import CleanOptions, clean


def clean_labels(source: TextIO, destination: TextIO, column: str) -> int:
    """Return the number of changed rows, retaining all other field values."""
    rows = csv.reader(source, strict=True)
    header = next(rows, None)
    if header is None or header.count(column) != 1:
        raise ValueError("expected exactly one selected column in the header")
    index = header.index(column)
    # CSV records default to CRLF so embedded CR/LF in cells are quoted.
    writer = csv.writer(destination)
    writer.writerow(header)
    options = CleanOptions(
        normalize_newlines=False,
        remove_leading_bom=False,
        remove_zero_width_space=True,
    )
    changed_rows = 0
    for row_number, row in enumerate(rows, 2):
        if len(row) != len(header):
            raise ValueError(f"CSV record {row_number} has the wrong number of fields")
        result = clean(row[index], options)
        changed_rows += result.changed
        row[index] = result.text
        writer.writerow(row)
    return changed_rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("column")
    args = parser.parse_args()
    # Explicit UTF-8 and untranslated newlines on every platform.
    sys.stdout.reconfigure(encoding="utf-8", newline="")
    try:
        with args.input.open(encoding="utf-8-sig", newline="") as source:
            changed_rows = clean_labels(source, sys.stdout, args.column)
        print(f"Changed rows: {changed_rows}", file=sys.stderr)
        return 0
    except (OSError, UnicodeError, ValueError, csv.Error) as exc:
        print(f"CSV cleanup failed: {str(exc)!r}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
