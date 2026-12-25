"""Explicit, optional pandas adapters. Importing this module needs no pandas."""
from __future__ import annotations

from collections.abc import Hashable, Iterable
from dataclasses import dataclass
from operator import index
from typing import TYPE_CHECKING

from .core import CleanOptions, ScanReport, clean, scan

if TYPE_CHECKING:
    from pandas import DataFrame


@dataclass(frozen=True)
class CellScan:
    """A finding-bearing string cell; row positions distinguish duplicate labels."""

    row_position: int
    index_label: Hashable
    column_label: Hashable
    report: ScanReport


def _column_positions(frame: DataFrame, columns: Iterable[Hashable]) -> list[int]:
    try:
        from pandas import DataFrame
    except ImportError as exc:
        raise ImportError(
            "pandas is optional; install pandas to use textclinic.pandas_adapter"
        ) from exc
    if not isinstance(frame, DataFrame):
        raise TypeError("frame must be a pandas DataFrame")
    if isinstance(columns, (str, bytes)):
        raise TypeError("columns must be an iterable of exact column labels")
    positions = []
    seen = set()
    for label in columns:
        try:
            location = frame.columns.get_loc(label)
        except KeyError:
            raise KeyError(f"unknown column: {label!r}") from None
        try:
            position = index(location)
        except TypeError:
            raise ValueError(f"column label must select exactly one column: {label!r}") from None
        if position in seen:
            raise ValueError(f"duplicate selected column: {label!r}")
        seen.add(position)
        positions.append(position)
    return positions


def scan_dataframe(
    frame: DataFrame,
    *,
    columns: Iterable[Hashable],
    max_findings: int | None = 1000,
) -> tuple[CellScan, ...]:
    """Inspect selected string cells with findings, without changing the frame.

    Results are ordered by selected column then row position. Limits apply per
    cell. Non-string values, including missing values, are skipped.
    """
    positions = _column_positions(frame, columns)
    # Validate the limit even for an empty frame.
    scan("", max_findings=max_findings)
    found = []
    for position in positions:
        column_label = frame.columns[position]
        for row_position, value in enumerate(frame.iloc[:, position]):
            if isinstance(value, str):
                report = scan(value, max_findings=max_findings)
                if report.total:
                    found.append(CellScan(
                        row_position, frame.index[row_position], column_label, report
                    ))
    return tuple(found)


def clean_dataframe(
    frame: DataFrame,
    *,
    columns: Iterable[Hashable],
    options: CleanOptions | None = None,
) -> DataFrame:
    """Return a copy with selected string cells cleaned, preserving other data.

    If changing a value would violate its pandas dtype (e.g. a categorical
    value not in the categories), raise TypeError and leave the input intact.
    Object-valued cells are not recursively copied, and are never modified.
    """
    positions = _column_positions(frame, columns)
    clean("", options)  # Validate options even for an empty frame.
    result = frame.copy(deep=True)
    for position in positions:
        for row_position, value in enumerate(frame.iloc[:, position]):
            if isinstance(value, str):
                transformed = clean(value, options)
                if transformed.changed:
                    try:
                        result.iat[row_position, position] = transformed.text
                    except (TypeError, ValueError) as exc:
                        raise TypeError(
                            f"cleaned value incompatible with column {frame.columns[position]!r} dtype"
                        ) from exc
    return result
