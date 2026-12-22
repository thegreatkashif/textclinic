"""Inspect and clean Unicode text locally."""
from .core import Change, CleanOptions, CleanReport, Finding, ScanReport, clean, scan

__version__ = "0.1.0"
__all__ = [
    "Change", "CleanOptions", "CleanReport", "Finding", "ScanReport",
    "clean", "scan",
]
