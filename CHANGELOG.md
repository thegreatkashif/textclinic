# Changelog

## 0.2.0

- Add streaming scans for decoded chunks via `scan_chunks()` and incremental UTF-8 CLI input.
- Keep full counts and exact positions while bounding retained findings; cleaning still reads the entire input.
- Add a self-contained, offline browser playground with explicit cleanup and multilingual examples.
- Add package discovery links and browser-engine parity tests.

## 0.1.0

- Local Unicode diagnostics with positions, severity, bounded detail, and total counts.
- Conservative cleaning plus explicit transformation options.
- UTF-8 command-line interface with JSON auditing and check mode.
- Python API, typed marker, test suite and cross-platform CI definition.
