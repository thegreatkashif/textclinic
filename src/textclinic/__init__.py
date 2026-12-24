"""Inspect and clean Unicode text locally."""
from .core import Change, CleanOptions, CleanReport, Finding, ScanReport, clean, scan, scan_chunks

__version__ = "0.2.0"
__all__ = [
    "Change", "CleanOptions", "CleanReport", "Finding", "ScanReport",
    "clean", "scan", "scan_chunks",
]
