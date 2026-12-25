"""Local, strict UTF-8 file processing with non-destructive defaults."""
from __future__ import annotations

import codecs
from collections import Counter
from collections.abc import Iterator, Sequence
import csv
from dataclasses import dataclass, replace
import io
import json
import os
from pathlib import Path
import stat
import tempfile
from typing import TYPE_CHECKING, BinaryIO

from .core import Change, CleanOptions, ScanReport, clean, scan_chunks

if TYPE_CHECKING:
    from .recipes import Recipe

SUPPORTED_SUFFIXES = frozenset({".txt", ".md", ".log", ".csv", ".json"})
DEFAULT_MAX_DOCUMENT_BYTES = 8 * 1024 * 1024
DEFAULT_CHUNK_SIZE = 65536
DEFAULT_MAX_OUTPUT_BYTES = 16 * 1024 * 1024
_WINDOWS = os.name == "nt"


class FileError(ValueError):
    """Unsupported file or transformation; diagnostics omit file contents."""


@dataclass(frozen=True)
class FileCleanResult:
    source: Path
    destination: Path | None
    changes: tuple[Change, ...]
    bytes_written: int
    changed: bool
    notes: tuple[str, ...] = ()


def _positive_int(value: int, name: str) -> None:
    if type(value) is not int or value <= 0:
        raise FileError(f"{name} must be a positive integer")


def _path(path: str | os.PathLike[str]) -> Path:
    result = Path(path).absolute()
    if ".." in result.parts:
        raise FileError("parent traversal ('..') is not supported")
    return result


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _check_path(path: Path, *, missing_leaf: bool = False) -> os.stat_result | None:
    """Check every component without resolving symlinks or reparse points."""
    parts = path.parts
    current = Path(parts[0])
    for part in parts[1:]:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            if missing_leaf and current == path:
                return None
            raise FileError("path or parent directory does not exist") from None
        if _is_link(info):
            raise FileError("symbolic links and reparse points are not supported")
        if current != path and not stat.S_ISDIR(info.st_mode):
            raise FileError("path parent must be a directory")
    return path.lstat()


def _source(path: str | os.PathLike[str]) -> tuple[Path, os.stat_result]:
    source = _path(path)
    if source.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise FileError("unsupported file suffix")
    info = _check_path(source)
    if info is None or not stat.S_ISREG(info.st_mode):
        raise FileError("source must be a regular file")
    return source, info


def _identity(info: os.stat_result) -> tuple[int, ...]:
    # Compare snapshots made by the same API (lstat to lstat). Keep the
    # metadata timestamp, mode and link count for pre-publication checks.
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_mode, info.st_nlink)


def _opened_matches(info: os.stat_result, opened: os.stat_result) -> bool:
    """Compare path metadata with the just-opened descriptor safely."""
    if not _WINDOWS:
        return _identity(info) == _identity(opened)

    # CPython on Windows may expose creation time from lstat() but metadata
    # change time from fstat() in st_ctime_ns (python/cpython#157671).
    # Match the actual file identity and content metadata; birth time is
    # stable across both APIs on Python versions which expose it.
    if not info.st_ino or not opened.st_ino:
        return False  # no reliable file identifier: fail closed
    path_key = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    fd_key = (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
    if path_key != fd_key:
        return False
    path_birth = getattr(info, "st_birthtime_ns", None)
    fd_birth = getattr(opened, "st_birthtime_ns", None)
    return path_birth is None or fd_birth is None or path_birth == fd_birth


def _open_source(source: Path, info: os.stat_result) -> BinaryIO:
    fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) |
                 getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0))
    try:
        opened = os.fstat(fd)
        if (not stat.S_ISREG(opened.st_mode) or _is_link(opened)
                or not _opened_matches(info, opened)):
            raise FileError("source changed while opening")
        # On Windows the cross-API check cannot compare ctime, but the
        # path-to-path snapshot can. Also recheck link status and all parent
        # components after opening, before exposing the descriptor.
        _unchanged(source, info)
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def iter_files(
    root: str | os.PathLike[str], *, recursive: bool = True,
    suffixes: Sequence[str] | frozenset[str] = SUPPORTED_SUFFIXES,
) -> Iterator[Path]:
    """Walk regular UTF-8 file candidates; skip links and unsupported suffixes.

    This lists candidates, not validated encodings. Directory operations are
    per-file, not an atomic batch. Unsupported files are left untouched.
    """
    start = _path(root)
    info = _check_path(start)
    if info is None or not stat.S_ISDIR(info.st_mode):
        raise FileError("folder root must be a directory")
    allowed = frozenset(s.lower() for s in suffixes)
    if not allowed <= SUPPORTED_SUFFIXES:
        raise FileError("unsupported file suffix in filter")

    def walk(directory: Path) -> Iterator[Path]:
        _check_path(directory)
        for item in sorted(directory.iterdir()):
            entry = item.lstat()
            if _is_link(entry):
                continue
            if stat.S_ISDIR(entry.st_mode) and recursive:
                yield from walk(item)
            elif stat.S_ISREG(entry.st_mode) and item.suffix.lower() in allowed:
                yield item

    yield from walk(start)


def _decoded(stream: BinaryIO, chunk_size: int) -> Iterator[str]:
    decoder = codecs.getincrementaldecoder("utf-8")("strict")
    seen = 0
    while True:
        data = stream.read(chunk_size)
        buffered = len(decoder.getstate()[0])
        try:
            text = decoder.decode(data, final=not data)
        except UnicodeDecodeError as exc:
            raise FileError(f"invalid UTF-8 at byte {seen - buffered + exc.start}") from None
        if b"\x00" in data:
            raise FileError("NUL byte found; refusing possible binary data")
        if text:
            yield text
        seen += len(data)
        if not data:
            return


def scan_file(
    path: str | os.PathLike[str], *, max_findings: int | None = 1000,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> ScanReport:
    """Inspect a serialized UTF-8 file incrementally, without parsing CSV/JSON.

    Escaped JSON characters are not decoded by this raw scan; cleaning JSON
    operates on parsed values. Offsets retain the original scan() semantics.
    """
    _positive_int(chunk_size, "chunk_size")
    source, info = _source(path)
    with _open_source(source, info) as stream:
        report = scan_chunks(_decoded(stream, chunk_size), max_findings=max_findings)
    _unchanged(source, info)
    return report


def _unchanged(source: Path, original: os.stat_result) -> None:
    current = _check_path(source)
    if current is None or _identity(current) != _identity(original):
        raise FileError("source changed during processing")


def _bounded_text(stream: BinaryIO, limit: int) -> tuple[bytes, str]:
    original = stream.read(limit + 1)
    if len(original) > limit:
        raise FileError("document exceeds the configured whole-document byte limit")
    text = "".join(_decoded(io.BytesIO(original), DEFAULT_CHUNK_SIZE))
    return original, text


def _apply(
    text: str, options: CleanOptions | None, recipe: Recipe | None,
    max_output_chars: int,
) -> tuple[str, tuple[Change, ...]]:
    if recipe is None:
        result = clean(text, options)
    else:
        from .recipes import preview
        try:
            result = preview(text, recipe, max_output_chars=max_output_chars)
        except ValueError:
            raise FileError("recipe expansion exceeds bounded output limit") from None
    return result.text, result.changes


def _ordered_changes(counts: Counter[str]) -> tuple[Change, ...]:
    return tuple(Change(name, count) for name, count in counts.items() if count)


def _stream_text(
    stream: BinaryIO, output: BinaryIO | None,
    options: CleanOptions, chunk_size: int,
) -> tuple[int, tuple[Change, ...], bool]:
    # Preserve the only cross-chunk states for streamable cleaning: leading
    # BOM runs and CRLF boundaries. NFC and trimming are whole-document modes.
    opts = replace(options, remove_leading_bom=False)
    counts: Counter[str] = Counter(dict.fromkeys((
        "remove-leading-bom", "normalize-newlines", "replace-nonbreaking-spaces",
        "remove-zero-width-space", "remove-controls", "remove-bidi-controls",
    ), 0))
    leading = options.remove_leading_bom
    pending_cr = ""
    output_count = 0

    def emit(text: str) -> None:
        nonlocal output_count
        result = clean(text, opts)
        for change in result.changes:
            counts[change.operation] += change.count
        encoded = result.text.encode("utf-8")
        if output is not None:
            output.write(encoded)
        output_count += len(encoded)

    for chunk in _decoded(stream, chunk_size):
        if leading:
            stripped = chunk.lstrip("\ufeff")
            counts["remove-leading-bom"] += len(chunk) - len(stripped)
            chunk = stripped
            if not chunk:
                continue
            leading = False
        chunk = pending_cr + chunk
        pending_cr = ""
        if options.normalize_newlines and chunk.endswith("\r"):
            chunk, pending_cr = chunk[:-1], "\r"
        emit(chunk)
    if pending_cr:
        emit(pending_cr)
    changes = _ordered_changes(counts)
    return output_count, changes, bool(changes)


def _consume_budget(remaining: int, count: int) -> int:
    remaining -= count
    if remaining < 0:
        raise FileError("output exceeds the configured whole-document byte limit")
    return remaining


def _utf8_length(text: str) -> int:
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise FileError("output cannot be encoded as strict UTF-8") from None


class _BoundedCSVOutput(io.StringIO):
    """Hold at most the configured serialized UTF-8 byte limit."""
    def __init__(self, budget: int) -> None:
        super().__init__(newline="")
        self.remaining = budget

    def write(self, text: str) -> int:
        self.remaining = _consume_budget(self.remaining, _utf8_length(text))
        return super().write(text)


def _csv_transform(
    text: str, columns: Sequence[str], options: CleanOptions | None,
    recipe: Recipe | None, output_limit: int,
) -> tuple[str, tuple[Change, ...]]:
    if isinstance(columns, str) or not columns or len(set(columns)) != len(columns):
        raise FileError("CSV requires distinct, explicitly selected columns")
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    reader = csv.reader(io.StringIO(text[len(bom):], newline=""), strict=True)
    target = _BoundedCSVOutput(_consume_budget(output_limit, len(bom.encode("utf-8"))))
    writer = csv.writer(target)
    counts: Counter[str] = Counter()
    changed = False
    try:
        header = next(reader, None)
        if not header or any(not name for name in header) or len(set(header)) != len(header):
            raise FileError("CSV header is missing, empty or duplicate")
        if any(name not in header for name in columns):
            raise FileError("selected CSV column is not present in the header")
        indices = frozenset(header.index(name) for name in columns)
        writer.writerow(header)
        for row in reader:
            if len(row) != len(header):
                raise FileError(f"CSV row ending at line {reader.line_num} has wrong field count")
            remaining = target.remaining
            for index, original_value in enumerate(row):
                if index in indices:
                    row[index], changes = _apply(original_value, options, recipe, remaining)
                    changed |= row[index] != original_value
                    for change in changes:
                        counts[change.operation] += change.count
                remaining = _consume_budget(remaining, _utf8_length(row[index]))
            writer.writerow(row)
    except csv.Error:
        raise FileError(f"invalid CSV near physical line {reader.line_num}") from None
    changes = _ordered_changes(counts)
    return (bom + target.getvalue() if changed else text), changes


@dataclass(frozen=True)
class _JSONNumber:
    source: str


def _json_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise FileError("duplicate JSON object key")
        result[key] = value
    return result


def _reject_constant(_value: str) -> object:
    raise FileError("nonstandard JSON numeric constant")


def _json_dump(value: object) -> str:
    # Keep exact numeric lexemes (including high precision/exponents) and
    # never round untouched JSON numbers through a Python float.
    if isinstance(value, _JSONNumber):
        return value.source
    if isinstance(value, dict):
        return "{" + ", ".join(
            json.dumps(key, ensure_ascii=True) + ": " + _json_dump(item)
            for key, item in value.items()
        ) + "}"
    if isinstance(value, list):
        return "[" + ", ".join(_json_dump(item) for item in value) + "]"
    return json.dumps(value, ensure_ascii=True, allow_nan=False)


def _json_string_size(text: str) -> int:
    """Exact byte size of json.dumps(text, ensure_ascii=True), without allocating it."""
    size = 2  # quotes
    for char in text:
        code = ord(char)
        if char in '\b\f\n\r\t"\\':
            size += 2
        elif 32 <= code < 127:
            size += 1
        elif code <= 0xFFFF:
            size += 6
        else:
            size += 12
    return size


def _json_size(value: object, remaining: int) -> int:
    """Consume the escaped serialized budget before constructing the output."""
    if isinstance(value, _JSONNumber):
        return _consume_budget(remaining, len(value.source))
    if isinstance(value, dict):
        remaining = _consume_budget(remaining, 2 + max(0, len(value) - 1) * 2)
        for key, item in value.items():
            remaining = _consume_budget(remaining, _json_string_size(key) + 2)
            remaining = _json_size(item, remaining)
        return remaining
    if isinstance(value, list):
        remaining = _consume_budget(remaining, 2 + max(0, len(value) - 1) * 2)
        for item in value:
            remaining = _json_size(item, remaining)
        return remaining
    if isinstance(value, str):
        return _consume_budget(remaining, _json_string_size(value))
    return _consume_budget(remaining, len(json.dumps(value, ensure_ascii=True, allow_nan=False)))


def _json_transform(
    text: str, options: CleanOptions | None, recipe: Recipe | None, output_limit: int,
) -> tuple[str, tuple[Change, ...]]:
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    counts: Counter[str] = Counter()
    remaining = _consume_budget(output_limit, len(bom.encode("utf-8")))

    def transform(value: object) -> object:
        nonlocal remaining
        if isinstance(value, str):
            value, changes = _apply(value, options, recipe, remaining)
            remaining = _consume_budget(remaining, len(value.encode("utf-8", "surrogatepass")))
            for change in changes:
                counts[change.operation] += change.count
            return value
        if isinstance(value, list):
            return [transform(item) for item in value]
        if isinstance(value, dict):
            transformed: dict[str, object] = {}
            for key, item in value.items():
                remaining = _consume_budget(remaining, len(key.encode("utf-8", "surrogatepass")))
                transformed[key] = transform(item)
            return transformed
        return value

    try:
        parsed = json.loads(text[len(bom):], object_pairs_hook=_json_object,
                            parse_int=_JSONNumber, parse_float=_JSONNumber,
                            parse_constant=_reject_constant)
        transformed = transform(parsed)
        changes = _ordered_changes(counts)
        if transformed != parsed:
            _json_size(transformed, _consume_budget(output_limit, len(bom.encode("utf-8"))))
            return bom + _json_dump(transformed), changes
        return text, changes
    except json.JSONDecodeError as exc:
        raise FileError(f"invalid JSON at line {exc.lineno}, column {exc.colno}") from None
    except RecursionError:
        raise FileError("JSON nesting is too deep") from None


def _process(
    stream: BinaryIO, output: BinaryIO | None, suffix: str,
    options: CleanOptions | None, recipe: Recipe | None,
    csv_columns: Sequence[str] | None, json_values: bool,
    limit: int, chunk_size: int, output_limit: int,
) -> tuple[int, tuple[Change, ...], bool, tuple[str, ...]]:
    if suffix not in {".csv", ".json"} and recipe is None and options is not None:
        if not options.normalize_nfc and not options.trim_line_endings:
            size, changes, changed = _stream_text(stream, output, options, chunk_size)
            return size, changes, changed, ()
    original, text = _bounded_text(stream, limit)
    notes: tuple[str, ...] = ()
    if suffix == ".csv":
        assert csv_columns is not None
        transformed, changes = _csv_transform(text, csv_columns, options, recipe, output_limit)
        notes = ("CSV uses comma-delimited, quoted fields; changed output is reserialized with CRLF rows. Other field values and header names are preserved.",)
    elif suffix == ".json":
        assert json_values
        transformed, changes = _json_transform(text, options, recipe, output_limit)
        notes = ("Changed JSON is reserialized; key names, data structure and numeric lexemes are preserved. Non-ASCII characters may be escaped.",)
    else:
        transformed, changes = _apply(text, options, recipe, output_limit)
    try:
        encoded = transformed.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        raise FileError("output cannot be encoded as strict UTF-8") from None
    _consume_budget(output_limit, len(encoded))
    if output is not None:
        output.write(encoded)
    return len(encoded), changes, encoded != original, notes


def clean_file(
    source: str | os.PathLike[str],
    destination: str | os.PathLike[str] | None = None,
    *,
    options: CleanOptions | None = None,
    recipe: Recipe | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    csv_columns: Sequence[str] | None = None,
    json_values: bool = False,
    max_document_bytes: int = DEFAULT_MAX_DOCUMENT_BYTES,
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> FileCleanResult:
    """Clean to a new file, or atomically overwrite only the explicit source.

    Plain streamable options use bounded incremental strict UTF-8 decoding.
    NFC, trailing whitespace trimming, custom rules, mojibake repair and structured data require
    bounded whole-document input and output (defaults 8 MiB/16 MiB). CSV requires named columns, and JSON
    requires json_values=True; JSON keys are never modified. Dry run writes
    nothing and reports projected output bytes. Existing separate destinations,
    links, possible binary data, and hard-linked in-place sources are refused.

    Supply canonical paths, including their parents (on macOS, for example,
    /private/var rather than the /var symlink). This API never resolves
    links for the caller. Source/parent paths are checked before opening
    and publishing; avoid concurrent directory replacements.
    """
    _positive_int(max_document_bytes, "max_document_bytes")
    _positive_int(max_output_bytes, "max_output_bytes")
    _positive_int(chunk_size, "chunk_size")
    if options is not None and recipe is not None:
        raise FileError("options and recipe are mutually exclusive")
    if recipe is not None:
        from .recipes import Recipe
        if not isinstance(recipe, Recipe):
            raise FileError("recipe must be Recipe")
        if not recipe.rules and not recipe.repair_mojibake:
            options = recipe.options
            recipe = None
    if recipe is None:
        options = options or CleanOptions()
        if not isinstance(options, CleanOptions):
            raise FileError("options must be CleanOptions")
    original, info = _source(source)
    suffix = original.suffix.lower()
    if (suffix == ".csv") != (csv_columns is not None):
        raise FileError("CSV cleaning requires selected columns only for CSV files")
    if (suffix == ".json") != json_values:
        raise FileError("JSON cleaning requires explicit json_values=True only for JSON files")

    dest = _path(destination) if destination is not None else None
    if overwrite:
        if dest is not None and dest != original:
            raise FileError("overwrite permits replacing only the source")
        dest = original
        if info.st_nlink != 1:
            raise FileError("refusing to overwrite a hard-linked source")
    elif dest is not None:
        if dest == original or _check_path(dest, missing_leaf=True) is not None:
            raise FileError("destination already exists; choose a new path")
    elif not dry_run:
        raise FileError("destination required unless overwrite is explicit")

    if dry_run:
        with _open_source(original, info) as stream:
            size, changes, changed, notes = _process(
                stream, None, suffix, options, recipe, csv_columns, json_values,
                max_document_bytes, chunk_size, max_output_bytes,
            )
        _unchanged(original, info)
        return FileCleanResult(original, dest, changes, size, changed, notes)
    assert dest is not None
    temp: Path | None = None
    try:
        fd, name = tempfile.mkstemp(prefix=".textclinic-", dir=dest.parent)
        temp = Path(name)
        with os.fdopen(fd, "wb") as output, _open_source(original, info) as stream:
            size, changes, changed, notes = _process(
                stream, output, suffix, options, recipe, csv_columns, json_values,
                max_document_bytes, chunk_size, max_output_bytes,
            )
            output.flush()
            os.fsync(output.fileno())
        _unchanged(original, info)
        if overwrite:
            if changed:
                os.chmod(temp, stat.S_IMODE(info.st_mode))
                _unchanged(original, info)
                os.replace(temp, dest)
        else:
            if _check_path(dest, missing_leaf=True) is not None:
                raise FileError("destination already exists; choose a new path")
            # Unlike rename/replace, hard linking a same-directory staged file
            # cannot overwrite a concurrent destination. If unsupported on
            # this filesystem, fail safely rather than weakening no-clobber.
            os.link(temp, dest)
        return FileCleanResult(original, dest, changes, size, changed, notes)
    except FileExistsError:
        raise FileError("destination already exists; choose a new path") from None
    except UnicodeEncodeError:
        raise FileError("output cannot be encoded as strict UTF-8") from None
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
