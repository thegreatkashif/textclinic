# TextClinic

**Find invisible Unicode characters. Clean text without losing its language.**

Created by **Mohammad Kashif Rather**.

TextClinic is a dependency-free Python 3.10+ library and command-line tool for
inspecting and cleaning copied text, exported data, documents and model input.
It runs locally with no telemetry or required runtime dependencies. File output
and in-place changes must be requested explicitly.

[![PyPI version](https://img.shields.io/pypi/v/textclinic)](https://pypi.org/project/textclinic/)
[![Python versions](https://img.shields.io/pypi/pyversions/textclinic)](https://pypi.org/project/textclinic/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](https://github.com/thegreatkashif/textclinic/blob/main/LICENSE)
Unicode reference data is separately licensed under [Unicode-3.0](https://github.com/thegreatkashif/textclinic/blob/main/src/textclinic/data/UNICODE-LICENSE.txt).

## See the invisible

Two strings can render almost identically and still produce different results:

```python
from textclinic import scan, clean, CleanOptions

a = "invoice"
b = "in\u200bvoice"

assert a != b
print(scan(b).findings[0].codepoint)   # U+200B
assert clean(b, CleanOptions(remove_zero_width_space=True)).text == a
```

TextClinic finds the original character and position first. Cleanup is
explicit, so you can retain joiners that are meaningful in Persian, other
writing systems, and emoji. No required dependencies or runtime network calls.

[![Demo: inspect copied text, then selectively remove a zero-width space while preserving Persian and emoji joiners.](https://raw.githubusercontent.com/thegreatkashif/textclinic/main/docs/assets/textclinic-demo.gif)](https://thegreatkashif.github.io/textclinic/)

**Try the browser companion:** [Live Unicode playground](https://thegreatkashif.github.io/textclinic/).
For offline use, download [the self-contained HTML](https://raw.githubusercontent.com/thegreatkashif/textclinic/main/docs/index.html) and open it locally.
The browser companion runs locally and mirrors the original core scan and
cleanup operations. Advanced inspection, recipes and file integrations are
Python/CLI-only. For exact file input, use the Python CLI.

## What is included in 0.3.0

- Opt-in advanced inspection of selected mixed-script, possible-confusable and
  likely mojibake patterns using licensed Unicode 16.0.0 reference data.
- Explicit recipes, bounded previews and conservative, reversible repair.
- Safe file and folder scanning, selected CSV/JSON value cleanup, and explicit
  output or overwrite modes; existing originals are kept by default.
- Optional pandas adapter, explicit trusted plugin registry, read-only pre-commit
  hook and GitHub Action.

See the [complete guide](https://github.com/thegreatkashif/textclinic/blob/main/docs/guide-v0.3.md), [integrations](https://github.com/thegreatkashif/textclinic/blob/main/docs/integrations.md),
[benchmarks](https://github.com/thegreatkashif/textclinic/blob/main/benchmarks/README.md) and [changelog](https://github.com/thegreatkashif/textclinic/blob/main/CHANGELOG.md). Advanced
findings are heuristic, not a complete Unicode spoofing or encoding detector.

## Why?

Text copied from PDFs, web pages and spreadsheets often contains nonbreaking
spaces, byte-order marks, zero-width spaces, control characters, or mixed line
endings. These can cause surprising search results, parsing failures or
unwanted differences. But deleting every invisible character is not a good
solution: zero-width joiners and non-joiners are essential in many languages
and emoji sequences.

TextClinic separates **inspection** from **transformation**. It reports
potentially surprising characters with positions and severity, and lets you
choose which changes are appropriate.

## Installation

Install the latest published version from [PyPI](https://pypi.org/project/textclinic/).

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install textclinic
textclinic --version
```

The same verified wheel and source distribution are available from
[GitHub releases](https://github.com/thegreatkashif/textclinic/releases)
for offline installation.

Windows: use `.venv\Scripts\activate` (Command Prompt) or the appropriate
PowerShell activation script instead. From the source checkout, run
`python -m pip install .`.

## Python quick start

```python
from textclinic import CleanOptions, clean, scan

text = "\ufeffHello\u00a0world\r\nمی\u200cروم 👩\u200d💻"

report = scan(text)
for finding in report.findings:
    print(finding.line, finding.column, finding.codepoint, finding.kind)

result = clean(text, CleanOptions(replace_nonbreaking_spaces=True))
print(result.text)
print(result.changes)

assert "می\u200cروم" in result.text
assert "👩\u200d💻" in result.text
```

`scan()` returns immutable findings with Unicode names, offsets and types.
The default stores at most 1,000 findings, while counting every match.
Use `max_findings=None` to store all, or `0` to obtain counts only.

For large files or decoded streams, use `scan_chunks()` to avoid retaining
the entire input string:

```python
from textclinic import scan_chunks

with open("large-export.txt", encoding="utf-8", newline="") as source:
    report = scan_chunks(iter(lambda: source.read(65536), ""), max_findings=100)
print(report.total, report.warnings)
```

The report is identical to scanning the joined chunks, including character
positions across chunk boundaries. Keep `newline=""` to preserve original
line endings. Memory depends on the chunk size and retained findings, not the
full input length.

`clean()` returns a new string and a report of changes, never modifies the
original text. By default it removes an initial run of BOM characters and
converts CRLF/lone CR to LF. Everything else requires an explicit option.

## CLI

```sh
textclinic scan input.txt
textclinic scan --json --fail-on never input.txt
textclinic clean --report input.txt > cleaned.txt
textclinic clean --spaces --zero-width-space --nfc input.txt > cleaned.txt
textclinic clean --check input.txt
```

Use `-` or omit the file path to read UTF-8 from stdin. Output is UTF-8.
Scan incrementally decodes UTF-8 in 64 KiB blocks and creates no modified
text, so large exports can be inspected without loading the full file.
Ordinary `clean` writes text on stdout and reads the complete input; optional
`--report` writes machine-readable change counts to stderr. Always redirect
to a **different** path: the shell can truncate a file before a command runs.
For large plain-text files, use an explicit file output with streamable cleanup
options. For example, `textclinic clean input.txt --zero-width-space --output cleaned.txt`
processes incrementally and keeps the original. Operations such as NFC
normalization and CSV/JSON cleanup may require a bounded whole document; see
the complete guide for limits and preview options.

| Clean flag | Operation | Default |
|---|---|---|
| `--keep-newlines` | Keep CRLF and lone CR | Normalize to LF |
| `--keep-bom` | Keep leading BOM | Remove leading run |
| `--nfc` | Apply canonical Unicode normalization | Off |
| `--spaces` | Convert U+00A0, U+2007 and U+202F to ordinary spaces | Off |
| `--zero-width-space` | Remove U+200B | Off |
| `--controls` | Remove Unicode Cc controls except CR, LF and tab | Off |
| `--bidi-controls` | Remove listed directional marks/controls | Off |
| `--trim` | Trim trailing ASCII spaces/tabs at CR/LF or EOF | Off |

Opt-in flags can alter meaningful formatting, especially bidi controls,
nonbreaking spaces, zero-width spaces and Markdown trailing spaces. Use scan
first. Do not automatically normalize passwords, identifiers, signed data,
source code, or values requiring exact byte equality.

### Exit codes

- Scan: 0 when no matching failure threshold is met; 1 when it is; 2 on
  invalid arguments, invalid UTF-8 or I/O failure. Default threshold is warning.
- Clean: 0 on success; 2 on error. With `--check`, 1 when cleaning would change
  the text, 0 otherwise; nothing is written to stdout.

### Positions and detection limits

Offsets are zero-based Python Unicode code point indexes. Line/column are
one-based positions, not display-cell widths or UTF-8 byte offsets.
CRLF counts as one newline. Unicode line and paragraph separators are also
tracked. Matching is deterministic for the running interpreter's Unicode
database version (included in scan reports).

A finding does **not** prove a security issue. The optional advanced scanner
flags selected mixed-script and possible-confusable patterns, but cannot detect
all Unicode spoofing, encoding corruption or malicious text. It is not a
sanitizer for HTML, SQL, shell commands, filenames or spreadsheet formulae.
The optional repair uses a constrained reversible heuristic; it cannot
reconstruct lost text. Extract text from PDF/Word containers with an appropriate
parser first.

## Development

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
python -m textclinic --version
```

The tests cover multilingual scripts and emoji, line positions, finding limits,
explicit cleanup options, UTF-8 CLI behavior, exit codes and original-file
preservation. A cross-platform GitHub Actions test matrix is included.
See the exact workflow
results in [GitHub Actions](https://github.com/thegreatkashif/textclinic/actions)
for the tested commit. Browser-companion parity tests use Node.js:

```sh
python tests/compare.py
```

## License

Code: MIT. Bundled Unicode reference data: Unicode-3.0. Contributions welcome; small reproducible examples and tests are
especially helpful.
