# TextClinic integrations

These integrations are optional. TextClinic's core works without third-party
runtime dependencies and does not send text anywhere. New integrations below
require a revision or package release containing these files.

## pandas: inspect selected columns before cleaning

Install the optional pandas extra:

```sh
python -m pip install 'textclinic[pandas]'
```

```python
import pandas as pd
from textclinic import CleanOptions
from textclinic.pandas_adapter import scan_dataframe, clean_dataframe

frame = pd.DataFrame({
    "name": ["in\u200bvoice", None, "می\u200cروم", "👩\u200d💻"],
    "amount": [100, 200, 300, 400],
})
for cell in scan_dataframe(frame, columns=["name"]):
    print(cell.row_position, cell.column_label, cell.report.total)

result = clean_dataframe(
    frame,
    columns=["name"],
    options=CleanOptions(remove_zero_width_space=True),
)
assert result.loc[0, "name"] == "invoice"
assert result.loc[2, "name"] == "می\u200cروم"
assert result.loc[3, "name"] == "👩\u200d💻"
assert frame.loc[0, "name"] == "in\u200bvoice"
```

Exact column labels are required; ambiguous or duplicate selections raise an
error. Scans return reports only for string cells with findings, in selected
column and row order. Each report has a zero-based row position and original
index label, so duplicate index labels remain distinguishable. The finding limit
is per cell. Cleanup returns a DataFrame copy, skips missing and non-string
values, preserves labels and leaves unselected columns unchanged. It does not
recursively copy arbitrary Python objects inside cells. If a transformed string
cannot be stored in a column's existing dtype (such as an unknown categorical
value), cleanup raises instead of mutating the input or silently changing dtype.

## Explicit custom Python plugins

Register trusted callables in your own program, then explicitly choose which
ones to execute. No package discovery, file imports or implicit execution is
performed. Plugins are ordinary Python code, not a sandbox, and can change
meaning; only use code you trust.

```python
from textclinic.plugins import PluginRegistry

plugins = PluginRegistry()
plugins.register("lowercase", str.lower)
plugins.register("strip_outer", str.strip)
assert plugins.apply("  EXAMPLE  ", names=["strip_outer", "lowercase"]) == "example"
```

Names must be unique; unknown names are rejected before execution. A callable
must return a string. TextClinic's own scan/clean semantics do not change.

## pre-commit: read-only UTF-8 scan

After this hook is released, replace `<trusted-commit-or-tag>` with the exact
revision containing `.pre-commit-hooks.yaml`:

```yaml
repos:
  - repo: https://github.com/thegreatkashif/textclinic
    rev: <trusted-commit-or-tag>
    hooks:
      - id: textclinic
        files: '\.(py|md|json|csv)$'
```

Run `pre-commit run --all-files` once, then install the hook with
`pre-commit install`. It scans UTF-8 text, reports Unicode warnings, and
never rewrites the file. Restrict the file patterns to UTF-8 sources for your
project. Informational joiners, nonbreaking spaces and similar characters do
not fail by default; override with `args: ['--fail-on', 'any']` to fail on
every finding or `'never'` to report findings only (I/O and UTF-8 failures still
fail). File names including spaces are handled individually.

## GitHub Actions

After this composite action is available, use a trusted immutable commit SHA
from this repository instead of the placeholder below.

```yaml
name: Unicode check
on: [push, pull_request]
permissions:
  contents: read
jobs:
  unicode:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: thegreatkashif/textclinic@<trusted-commit-sha>
        with:
          paths: |
            README.md
            data/example.csv
          fail-on: warning
          max-findings: '50'
```

Paths are a nonempty newline-separated list of literal workspace-relative
UTF-8 files, not shell expressions or glob patterns. Absolute paths, paths
outside the checkout and nonfiles are rejected. The action uses its own
revision's Python source, does not install pandas or load plugins, and does not
need secrets, uploads, or repository-write permissions. The setup-python step
can contact GitHub to obtain the runtime. TextClinic only examines selected
local files and prints findings and positions, not the full contents.

Exit codes: 0 when the selected threshold is met, 1 when findings trigger
failure, 2 for file/decoding/argument errors. Errors take precedence over
findings when multiple files are scanned.
