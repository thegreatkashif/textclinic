# Clean a CSV display-label column without touching other fields

A zero-width space can make a display label fail an exact-match comparison:
`"invoice" == "in\u200bvoice"` is false. However, removing every invisible
character from a CSV risks changing real text. A Persian word may need
U+200C (zero-width non-joiner), an emoji sequence may need U+200D (zero-width
joiner), and an identifier may require exact equality.

This example intentionally targets **one human-readable label column**,
removing U+200B only. All other decoded CSV field values are passed unchanged.

## Try it

Install TextClinic 0.2.0 or newer and download this example from the
[repository](https://github.com/thegreatkashif/textclinic/tree/main/examples).

```sh
python -m pip install textclinic
```

Create a synthetic CSV with a deliberately invisible character in its label:

```python
import csv

with open("sample.csv", "w", encoding="utf-8", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(["id", "label", "note"])
    writer.writerow(["A1", "in\u200bvoice", "سلام 👩\u200d💻"])
    writer.writerow(["B2", "می\u200cروم", "keep, including the comma"])
```

Inspect it first using the CLI's incremental scanner:

```sh
textclinic scan --json --fail-on never sample.csv
```

The output includes a warning for U+200B and informational findings for U+200C,
U+200D and the CSV's CRLF line endings. It does not modify the file.

Now run the example:

```sh
python examples/clean_csv_labels.py sample.csv label > cleaned.csv
```

Use a **different, unused** output path to avoid truncating the source or an
existing file via shell redirection. On PowerShell versions that transcode
native output, use a shell with byte-preserving redirection (such as Bash or
Command Prompt) so the UTF-8 CSV stays UTF-8.

The script reports `Changed rows: 1` on stderr. To verify the result:

```python
import csv

with open("cleaned.csv", encoding="utf-8", newline="") as f:
    rows = list(csv.DictReader(f))
assert rows[0]["label"] == "invoice"
assert rows[0]["note"] == "سلام 👩\u200d💻"
assert rows[1]["label"] == "می\u200cروم"
assert rows[1]["note"] == "keep, including the comma"
```

## Limits

- The script uses Python's standard CSV dialect (comma-delimited, double
  quotes), accepts UTF-8 with or without a leading file BOM, and writes UTF-8
  with standard CRLF records. CSV quoting, bytes, and line endings may differ
  from the original even when field values have not changed.
- The file is parsed one record at a time; memory is proportional to record
  size, not the full file. Malformed input can produce a partial output before
  the script exits with status 2. Do not use that output if it fails.
- Only apply this after confirming U+200B is accidental in the chosen column.
  Do not use this example for passwords, identifiers, signed data, or values
  requiring exact byte equality. It is not a CSV formula-injection sanitizer.
