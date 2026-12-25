"""Explicit file and folder CLI modes; legacy stdin/file-to-stdout is separate."""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from pathlib import Path
import stat

from .advanced import scan_advanced
from .files import (
    FileCleanResult, FileError, _bounded_text, _check_path, _open_source,
    _path, _source, _unchanged, clean_file, iter_files, scan_file,
)
from .recipes import Recipe

_MAX_ADVANCED_BYTES = 8 * 1024 * 1024


def _error(exc: Exception) -> str:
    # Paths and control characters in errors are escaped, and file APIs never
    # put document values in diagnostics.
    return repr(str(exc))


def _advanced_file(path: Path, max_findings: int):
    source, info = _source(path)
    with _open_source(source, info) as stream:
        _, text = _bounded_text(stream, _MAX_ADVANCED_BYTES)
        report = scan_advanced(text, max_findings=max_findings)
    _unchanged(source, info)
    return report


def scan_folder(root: Path, *, max_findings: int, advanced: bool,
                recursive: bool) -> dict[str, object]:
    root = root.absolute()
    files = []
    errors = []
    counts: Counter[str] = Counter()
    total = warnings = 0
    for path in iter_files(root, recursive=recursive):
        relative = str(path.relative_to(root))
        try:
            report = (_advanced_file(path, max_findings) if advanced
                      else scan_file(path, max_findings=max_findings))
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append({"path": relative, "error": _error(exc)})
            continue
        payload = asdict(report)
        payload["truncated"] = report.truncated
        files.append({"path": relative, "report": payload})
        total += report.total
        warnings += report.warnings
        counts.update(report.counts)
    return {"files": files, "errors": errors, "total": total,
            "warnings": warnings, "counts": dict(sorted(counts.items()))}


def _file_payload(result: FileCleanResult) -> dict[str, object]:
    return {
        "source": str(result.source),
        "destination": str(result.destination) if result.destination is not None else None,
        "changed": result.changed,
        "changes": [asdict(change) for change in result.changes],
        "output_bytes": result.bytes_written,
        "notes": list(result.notes),
    }


def clean_one(path: Path, *, recipe: Recipe, destination: str | None,
              overwrite: bool, dry_run: bool, csv_columns: list[str] | None,
              json_values: bool) -> dict[str, object]:
    result = clean_file(path, destination, recipe=recipe, overwrite=overwrite,
                        dry_run=dry_run, csv_columns=csv_columns, json_values=json_values)
    return {**_file_payload(result), "dry_run": dry_run}


def _new_output_root(source: Path, destination: str) -> Path:
    root = _path(destination)
    if root == source or root.is_relative_to(source) or source.is_relative_to(root):
        raise FileError("output directory must be outside the input directory")
    parent = _check_path(root.parent)
    if parent is None or not stat.S_ISDIR(parent.st_mode):
        raise FileError("output directory parent must exist")
    if _check_path(root, missing_leaf=True) is not None:
        raise FileError("output directory already exists; choose a new path")
    return root


def _create_output_parent(root: Path, relative: Path) -> Path:
    target = root / relative
    parent = root
    # The output root was created by us. Check every path component before
    # creating a nested directory, and never follow a link into another tree.
    _check_path(root)
    for component in relative.parent.parts:
        parent /= component
        if _check_path(parent, missing_leaf=True) is None:
            parent.mkdir(mode=0o700)
        info = _check_path(parent)
        if info is None or not stat.S_ISDIR(info.st_mode):
            raise FileError("output parent must be a real directory")
    return target


def clean_folder(root: Path, *, recipe: Recipe, output_dir: str | None,
                 dry_run: bool, csv_columns: list[str] | None, json_values: bool,
                 recursive: bool) -> dict[str, object]:
    root = root.absolute()
    candidates = list(iter_files(root, recursive=recursive))
    if not dry_run and output_dir is None:
        raise FileError("folder cleaning requires --output-dir or a dry run")
    destination = _new_output_root(root, output_dir) if output_dir is not None else None
    results = []
    errors = []
    skipped = []
    plans = []

    # Dry-run every candidate first, so malformed data or mismatched
    # structured columns cannot produce a half-created output tree in
    # ordinary conditions. Actual writing remains per-file, not atomic.
    for path in candidates:
        relative = path.relative_to(root)
        suffix = path.suffix.lower()
        if suffix == ".csv" and csv_columns is None:
            skipped.append({"path": str(relative), "reason": "CSV requires --csv-column"})
            continue
        if suffix == ".json" and not json_values:
            skipped.append({"path": str(relative), "reason": "JSON requires --json-values"})
            continue
        kwargs = {"recipe": recipe, "csv_columns": csv_columns if suffix == ".csv" else None,
                  "json_values": suffix == ".json" and json_values}
        try:
            result = clean_file(path, dry_run=True, **kwargs)
        except (OSError, UnicodeError, ValueError) as exc:
            errors.append({"path": str(relative), "error": _error(exc)})
            continue
        payload = _file_payload(result)
        payload["source"] = str(relative)
        payload["destination"] = str(destination / relative) if destination is not None else None
        payload["status"] = "planned"
        results.append(payload)
        plans.append((path, relative, kwargs))

    written = []
    preflight_failed = bool(errors)
    output_directory_created = False
    if not dry_run and not errors and plans:
        assert destination is not None
        try:
            destination.mkdir(mode=0o700)
            output_directory_created = True
        except OSError as exc:
            errors.append({"path": ".", "error": _error(exc)})
        else:
            # Re-read files via the checked file API; a changed/raced input
            # or output path fails explicitly. Earlier outputs may remain.
            for index, (path, relative, kwargs) in enumerate(plans):
                try:
                    target = _create_output_parent(destination, relative)
                    result = clean_file(path, target, **kwargs)
                except (OSError, UnicodeError, ValueError) as exc:
                    errors.append({"path": str(relative), "error": _error(exc)})
                    break
                payload = _file_payload(result)
                payload["source"] = str(relative)
                payload["status"] = "written"
                results[index] = payload
                written.append(str(relative))
    return {"files": results, "errors": errors, "skipped": skipped,
            "dry_run": dry_run, "written": written,
            "changed": any(item["changed"] for item in results),
            "partial_output": bool(written and errors),
            "preflight_failed": preflight_failed,
            "output_directory_created": output_directory_created}
