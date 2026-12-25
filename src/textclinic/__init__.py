"""Inspect and clean Unicode text locally."""
from .core import Change, CleanOptions, CleanReport, Finding, ScanReport, clean, scan, scan_chunks
from .advanced import UNICODE_SECURITY_DATA_VERSION, scan_advanced
from .recipes import LiteralRule, Recipe, PreviewReport, get_preset, preview, repair_mojibake
from .files import FileCleanResult, FileError, clean_file, iter_files, scan_file
from .plugins import PluginRegistry

__version__ = "0.3.0"
__all__ = [
    "Change", "CleanOptions", "CleanReport", "Finding", "ScanReport",
    "clean", "scan", "scan_chunks", "scan_advanced", "UNICODE_SECURITY_DATA_VERSION",
    "LiteralRule", "Recipe", "PreviewReport", "get_preset", "preview", "repair_mojibake",
    "FileCleanResult", "FileError", "clean_file", "iter_files", "scan_file", "PluginRegistry",
]
