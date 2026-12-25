"""Reproducible local TextClinic scans and cleanup of synthetic Unicode."""

from __future__ import annotations

import argparse
from collections.abc import Callable
import gc
import json
import platform
import statistics
import time
import tracemalloc
from typing import Iterator

from textclinic import CleanOptions, __version__, clean, scan, scan_chunks


_PATTERNS = {
    "ascii": "invoice,42,ordinary text\n",
    "multilingual": "in\u200bvoice,می\u200cروم,👩\u200d💻,café\u00a0notes\r\n",
    "dense": "\u200b\u202e\u00a0\u200c\u200d\ufeff\r\n",
}
_LIMIT = 100
_CHUNK_ROWS = 256


def chunks(pattern: str, rows: int) -> Iterator[str]:
    """Yield bounded text chunks without constructing the entire input."""
    for start in range(0, rows, _CHUNK_ROWS):
        yield pattern * min(_CHUNK_ROWS, rows - start)


def measure(operation: Callable[[], object], repeats: int) -> dict[str, float | int]:
    # Warm up once. Measure time without allocation tracing; tracing changes timing.
    operation()
    samples = []
    for _ in range(repeats):
        gc.collect()
        start = time.perf_counter()
        operation()
        samples.append(time.perf_counter() - start)

    # Independent peak allocation measurement, excluding pre-existing input.
    gc.collect()
    tracemalloc.start()
    try:
        result = operation()
        _, peak = tracemalloc.get_traced_memory()
        del result
    finally:
        tracemalloc.stop()

    return {
        "median_seconds": round(statistics.median(samples), 6),
        "peak_python_allocated_bytes": peak,
    }


def benchmark(rows: int, repeats: int) -> dict[str, object]:
    options = CleanOptions(
        normalize_newlines=False,
        remove_leading_bom=False,
        remove_zero_width_space=True,
    )
    results = []
    for name, pattern in _PATTERNS.items():
        text = pattern * rows
        expected = scan(text, max_findings=_LIMIT)
        assert scan_chunks(chunks(pattern, rows), max_findings=_LIMIT) == expected
        cleaned = clean(text, options)
        assert cleaned.text == text.replace("\u200b", "")
        del cleaned
        operations = {
            "bounded_scan": lambda: scan(text, max_findings=_LIMIT),
            "streaming_scan": lambda: scan_chunks(chunks(pattern, rows), max_findings=_LIMIT),
            "selective_cleanup": lambda: clean(text, options),
        }
        results.append({
            "case": name,
            "code_points": len(text),
            "utf8_bytes": len(text.encode("utf-8")),
            "findings": expected.total,
            "warnings": expected.warnings,
            "operations": {key: measure(operation, repeats) for key, operation in operations.items()},
        })

    return {
        "textclinic": __version__,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "rows_per_case": rows,
        "timing_repeats": repeats,
        "max_retained_findings": _LIMIT,
        "chunk_rows": _CHUNK_ROWS,
        "cases": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, default=2_000, metavar="1..10000")
    parser.add_argument("--repeats", type=int, default=3, metavar="1..7")
    args = parser.parse_args()
    if not 1 <= args.rows <= 10_000:
        parser.error("--rows must be between 1 and 10000")
    if not 1 <= args.repeats <= 7:
        parser.error("--repeats must be between 1 and 7")
    print(json.dumps(benchmark(args.rows, args.repeats), indent=2))


if __name__ == "__main__":
    main()
