# TextClinic 0.3 workflows

TextClinic's core library and CLI run on local UTF-8 text, with no telemetry,
network requests, required third-party runtime dependencies, or implicit
file writes. The features below require TextClinic 0.3 or later.
Installation or downloading the browser playground may require a connection;
the self-contained HTML playground works offline and supports the core
scan/clean operations, not all Python-only features.

## Inspect before cleaning

The ordinary scan reports invisible or otherwise potentially surprising
characters, with zero-based code-point offsets, one-based line and column
positions, warning/information levels, and complete counts even with a limit
on retained findings. The CLI and `scan_file()` can scan UTF-8 incrementally.

```sh
textclinic scan --json --fail-on never example.txt
```

Advanced inspection is opt-in and read-only:

```python
from textclinic.advanced import scan_advanced, UNICODE_SECURITY_DATA_VERSION

mixed = scan_advanced("A\u0391")
assert mixed.counts == {"mixed-script": 1, "possible-confusable": 1}
assert scan_advanced("caf\u00c3\u00a9").counts == {"possible-mojibake": 1}
print(UNICODE_SECURITY_DATA_VERSION)  # 16.0.0
```

```sh
textclinic scan --advanced --json --fail-on never example.txt
```

The advanced scanner includes core findings and three additional warning types:
mixed Latin/Greek/Cyrillic letters and combining marks within a token,
possible ASCII lookalikes in Latin-containing mixed tokens, and selected
likely mojibake sequences. It uses a bundled, licensed subset of the official
Unicode 16.0.0 data. The `ScanReport.unicode_version` field still describes
the running Python interpreter's Unicode database; the separate security-data
constant identifies the pinned reference. See
[the bundled license](../src/textclinic/data/UNICODE-LICENSE.txt).

This is not a full UTS #39 implementation or a complete confusable,
homograph, encoding or spoofing detector. Other scripts, digit lookalikes,
cross-token or some single-script confusables are not covered. Mixed-script
writing can be legitimate. Findings do not prove abuse or that text needs
changing. The advanced CLI reads the whole UTF-8 input and is limited to 8 MiB;
the default scan is incremental.

## Choose explicit recipes and preview changes

```python
from dataclasses import replace
from textclinic import CleanOptions
from textclinic.recipes import LiteralRule, Recipe, get_preset, preview

recipe = Recipe(
    options=CleanOptions(remove_zero_width_space=True),
    rules=(LiteralRule("old label", "new label"),),
)
raw = "in\u200bvoice old label می\u200cروم 👩\u200d💻"
result = preview(raw, recipe)
assert result.original == raw
assert result.text == "invoice new label می\u200cروم 👩\u200d💻"
assert result.changed
print([(change.operation, change.count) for change in result.changes])

# Explicit, reviewable encoding repair, not a promise to recover lost text.
repair = replace(get_preset("unicode"), repair_mojibake=True)
assert preview("CafÃ©", repair).text == "Café"
```

| Preset | Behavior |
| --- | --- |
| `safe` (default) | Remove initial BOM run and normalize CR/CRLF to LF only |
| `unicode` | Safe preset plus canonical NFC normalization |
| `plain-text` | Unicode preset plus conversion of selected nonbreaking spaces to ASCII spaces |

All presets preserve joiners; none automatically repairs mojibake or strips
zero-width spaces. The plain-text preset changes meaningful spacing in some
languages and layouts. Review the result first.

Mojibake repair is a constrained heuristic: it tries a single strict,
reversible whole-string Latin-1 or Windows-1252-to-UTF-8 conversion. It
requires plausible markers and ASCII alphanumeric context, rejects competing
candidates and some unsafe outputs, and leaves mixed Unicode, isolated or
ambiguous fragments and lost replacement characters unchanged. It cannot
determine intent or repair every encoding error; intended literal sequences
may resemble corruption.

Literal rules are case-sensitive, ordered, non-overlapping substitutions
(not regular expressions). Empty replacement strings delete the matched
literal; empty search strings are rejected. A rule can affect later rules.
Repair runs first, core cleanup next, literal rules last. Each operation
reports its own count; reapplying rules need not be idempotent. The preview
API caps input and intermediate output at 16 Mi code points by default
(`max_output_chars`), rejecting oversized transformations instead of writing
anything.

## CLI preview, check and local configuration

```sh
textclinic clean --preset unicode --zero-width-space --preview --json example.txt
textclinic check --preset unicode --zero-width-space --json example.txt
textclinic clean --preset unicode --zero-width-space example.txt > cleaned.txt
```

Preview prints only counts, never the original or transformed text, and exits
0 if it completes. Check prints counts and exits 1 when cleanup would change
the input or 0 if unchanged. Invalid arguments and processing errors exit 2.
The legacy single-input `clean --check` remains silent unless an explicit
report option is given. `clean --dry-run` is an alias of `clean --preview`. Ordinary `clean` writes UTF-8 on standard output;
`--report` sends change counts to stderr. Never redirect to the input or an
existing file you need, as the shell may truncate it before TextClinic runs.

Optional configuration is explicit, never auto-loaded. Create
`textclinic.json` if useful:

```json
{
  "scan": {
    "max_findings": 100,
    "fail_on": "warning",
    "json": true,
    "advanced": false
  },
  "clean": {
    "preset": "unicode",
    "remove_zero_width_space": true,
    "repair_mojibake": false,
    "rules": [{"old": "old label", "new": "new label"}]
  }
}
```

```sh
textclinic --config textclinic.json scan example.txt
textclinic --config textclinic.json clean --preview --json example.txt
textclinic --config textclinic.json clean --no-zero-width-space --no-rules --preview example.txt
```

The file must be strict UTF-8 JSON, at most 64 KiB. Unknown/duplicate keys,
invalid types or malformed rules fail before processing. Choose `scan` and/or
`clean` objects; at most 32 literal rules are allowed in config. Explicit
CLI options override config values, which override preset values. An explicit
CLI preset overrides the configured preset. `--no-rules` ignores configured
literal substitutions. Use `--no-repair-mojibake` to disable configured
repair. Files containing arbitrary code are not imported.

## Process individual files without implicit overwrites

The Python file API handles strict UTF-8 `.txt`, `.md`, `.log`, `.csv`
and `.json`. Create a synthetic file in a temporary directory and compare a
dry run with the actual separate output:

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from textclinic import CleanOptions
from textclinic.files import clean_file, iter_files, scan_file

with TemporaryDirectory() as folder:
    directory = Path(folder).resolve()
    source = directory / "sample.txt"
    destination = directory / "cleaned.txt"
    raw = "in\u200bvoice می\u200cروم"
    source.write_bytes(raw.encode("utf-8"))
    assert source in list(iter_files(directory))
    assert scan_file(source).warnings == 1

    opts = CleanOptions(remove_zero_width_space=True)
    plan = clean_file(source, destination, options=opts, dry_run=True)
    assert plan.changed and not destination.exists()

    outcome = clean_file(source, destination, options=opts)
    assert outcome.changed
    assert destination.read_bytes().decode("utf-8") == "invoice می\u200cروم"
    assert source.read_bytes().decode("utf-8") == raw
```

`FileCleanResult` reports the source and destination, changes, projected or
actual output bytes, whether bytes changed, and explanatory notes. By default
cleaning requires a new output path, unless it is a dry run. Existing separate
destinations are never overwritten. In-place replacement requires the
explicit `overwrite=True` option and a regular source file. Keep a backup.
The API rejects symlinks, reparse points, unsupported extensions and possible
binary NUL-containing inputs; it also rejects hard-linked in-place sources.
New output publication requires filesystem hardlink support for atomic
no-clobber. Never run against directories another process is actively moving.
A directory walk yields candidates, not validated UTF-8 files or an atomic
multi-file transaction.

Ordinary text can be cleaned incrementally for the streamable operations.
NFC, trailing whitespace trimming, recipes with custom rules or encoding
repair, CSV transformation and JSON transformation need a bounded whole
document (8 MiB input and 16 MiB output by default; `max_document_bytes` and
`max_output_bytes` let the caller choose limits). Supply canonical paths,
including parent directories (for example, on macOS resolve a trusted temporary
directory rather than passing a symlinked parent).
`scan_file()` always inspects the serialized input; escaped characters in JSON
are not decoded by that raw scan.

### File and directory commands

Use the file-aware CLI instead of shell redirection when you need a
non-clobbering separate output:

```sh
textclinic clean example.txt --zero-width-space --output example-clean.txt --dry-run --json
textclinic clean example.txt --zero-width-space --output example-clean.txt
textclinic clean labels.csv --csv-column label --zero-width-space --output labels-clean.csv
textclinic clean values.json --json-values --zero-width-space --output values-clean.json
```

`--csv-column` may be repeated to select multiple exact header names.
`--json-values` enables string-value cleanup while preserving keys.
`--in-place` explicitly replaces a single input file; preview and back up
before using it. Folder in-place edits are not supported.

For an existing `exports/` folder containing permitted UTF-8 sample data,
preview an entire directory, then create a new sibling output directory:

```sh
textclinic scan exports --json --fail-on never
textclinic clean exports --zero-width-space --csv-column label --json-values --dry-run --json
textclinic clean exports --zero-width-space --csv-column label --json-values --output-dir cleaned-exports --json
```

Directory mode recurses unless `--no-recursive` is set. Scan reports per-file
findings and the aggregate counts; `--max-findings` is a per-file cap. Cleanup
skips unsupported suffixes and links, and reports CSV/JSON files skipped if
their specific transformations were not selected. Output paths preserve the
relative file structure. The new output directory must not exist and must
be outside the source tree (not an ancestor of it either). The command
preflights selected files before creating output; validation errors prevent
initial writes. A later filesystem problem can leave already-written files
in the separate output directory, which the report marks as partial output.
There is no atomic batch replacement guarantee. Scan/check return 1 when
their selected failure condition is met and 2 for processing errors; clean
returns 0 on complete success and 2 on processing errors.

## Preserve CSV and JSON structure

Select the specific human-readable CSV columns that should change.
Do not clean identifiers or arbitrary data fields as a side effect.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
import csv
import json
from textclinic import CleanOptions
from textclinic.files import clean_file

with TemporaryDirectory() as folder:
    directory = Path(folder).resolve()
    opts = CleanOptions(remove_zero_width_space=True)

    source = directory / "labels.csv"
    target = directory / "labels-clean.csv"
    with source.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["id", "label"], ["ID\u200b1", "in\u200bvoice"]])
    clean_file(source, target, csv_columns=["label"], options=opts)
    with target.open(encoding="utf-8", newline="") as f:
        assert list(csv.DictReader(f)) == [{"id": "ID\u200b1", "label": "invoice"}]

    source = directory / "values.json"
    target = directory / "values-clean.json"
    source.write_text(json.dumps({"key\u200b": ["in\u200bvoice", 12]}), encoding="utf-8")
    clean_file(source, target, json_values=True, options=opts)
    assert json.loads(target.read_text(encoding="utf-8")) == {"key\u200b": ["invoice", 12]}
```

CSV uses the normal comma-delimited CSV dialect. It rejects duplicate or empty
headers and inconsistent row lengths, and leaves unselected field values
unchanged. Changed CSV can be reserialized with different quoting and CRLF
records. JSON cleanup explicitly visits string values recursively, never
keys; duplicate keys and nonstandard numeric constants are rejected. Numeric
precision and exponent spelling are preserved by the file processor, but
other serialization details can change. A no-op preserves exact original
bytes. This does not make CSV safe for spreadsheet formula evaluation or JSON
safe to embed in other languages. All transformations can alter semantics;
review outputs before using them.

## Optional integrations and project quality

See [integrations](integrations.md) for explicit pandas-column handling (`python -m pip install 'textclinic[pandas]'`),
trusted in-process Python callbacks, the read-only pre-commit hook and
GitHub Actions workflow. None are implicitly activated.

For reproducible synthetic performance checks, see the
[benchmark methodology](../benchmarks/README.md). For contribution and
release policy see [CONTRIBUTING.md](../CONTRIBUTING.md), and report suspected
vulnerabilities using [SECURITY.md](../SECURITY.md).
