# Changelog

## 0.3.0

### Added

- Opt-in advanced inspection of selected Latin/Greek/Cyrillic mixed-script,
  possible-confusable and mojibake patterns, using a licensed Unicode 16.0.0
  reference subset. These are heuristic warnings, not a full spoofing detector.
- Explicit named cleanup recipes, ordered literal rules, bounded previews and
  conservative reversible mojibake repair.
- Local UTF-8 file discovery, incremental scanning and non-destructive file
  cleanup with explicit overwrite/dry-run behavior; selected CSV columns
  and recursive JSON string-value cleanup, with structured-format
  validation and bounded whole-document processing.
- CLI preview/check mode, explicit validated JSON configuration, opt-in
  advanced inspection and safe single-file/folder output modes.
- Optional pandas adapter, trusted explicit plugin registry, read-only
  pre-commit hook and GitHub Actions integration.
- Reproducible synthetic benchmarks, offline/dependency-contract regression
  tests, contribution/release guidance, security reporting policy and
  practical CSV/file/integration documentation.

### Compatibility and limits

- Python 3.10+ remains the package minimum. There are no required third-party
  runtime dependencies; pandas is an optional integration.
- Existing default scans, cleanup behavior and legacy `clean --check`
  behavior are preserved. Advanced warnings and repair are opt-in.
- The browser companion is limited to the existing core scan and cleanup;
  advanced inspection and file/integration features are Python/CLI-only.
- File cleanup may change serialized CSV/JSON representation. Values and
  identifiers should be transformed only where the user explicitly chooses
  to do so.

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
