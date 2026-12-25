"""Command-line interface. Input and output are explicitly UTF-8."""
from __future__ import annotations

import argparse
import codecs
from dataclasses import asdict
import json
from pathlib import Path
import sys
from typing import BinaryIO

from . import __version__
from .config import ConfigError, load_config
from .cli_files import clean_folder, clean_one, scan_folder
from .core import CleanOptions, CleanReport, ScanReport, clean, scan_chunks
from .recipes import LiteralRule, PRESET_NAMES, PreviewReport, Recipe, get_preset, preview


_MAX_WHOLE_INPUT_BYTES = 8 * 1024 * 1024


def _input(path: str, *, max_bytes: int | None = None) -> str:
    def read(source: BinaryIO) -> str:
        raw = source.read() if max_bytes is None else source.read(max_bytes + 1)
        if max_bytes is not None and len(raw) > max_bytes:
            raise ValueError("whole-input mode is limited to 8 MiB")
        return raw.decode("utf-8", errors="strict")

    if path == "-":
        return read(sys.stdin.buffer)
    with Path(path).open("rb") as source:
        return read(source)


_SCAN_READ_SIZE = 64 * 1024


def _scan_stream(source: BinaryIO, max_findings: int) -> ScanReport:
    # The incremental decoder retains incomplete UTF-8 sequences between reads.
    blocks = iter(lambda: source.read(_SCAN_READ_SIZE), b"")
    return scan_chunks(
        codecs.iterdecode(blocks, "utf-8", errors="strict"),
        max_findings=max_findings,
    )


def _scan_input(path: str, max_findings: int) -> ScanReport:
    if path == "-":
        return _scan_stream(sys.stdin.buffer, max_findings)
    with Path(path).open("rb") as source:
        return _scan_stream(source, max_findings)


def _write(text: str) -> None:
    sys.stdout.buffer.write(text.encode("utf-8", errors="strict"))
    sys.stdout.buffer.flush()


def _nonnegative(value: str) -> int:
    try:
        result = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a nonnegative integer") from exc
    if result < 0:
        raise argparse.ArgumentTypeError("must be nonnegative")
    return result


def _config_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=argparse.SUPPRESS, metavar="PATH",
                        help="Explicit UTF-8 JSON configuration file (never auto-loaded)")


def _toggle(parser: argparse.ArgumentParser, enable: str, disable: str,
            dest: str, help_text: str = "") -> None:
    parser.add_argument(enable, dest=dest, action="store_true",
                        default=argparse.SUPPRESS, help=help_text)
    parser.add_argument(disable, dest=dest, action="store_false",
                        default=argparse.SUPPRESS)


def _add_file_options(parser: argparse.ArgumentParser, *, writing: bool) -> None:
    parser.add_argument("--csv-column", action="append", metavar="NAME",
                        help="Repeat for each selected CSV column")
    parser.add_argument("--json-values", action="store_true",
                        help="Clean JSON string values without changing keys")
    parser.add_argument("--no-recursive", action="store_true", help="Folder: skip subdirectories")
    if writing:
        output = parser.add_mutually_exclusive_group()
        output.add_argument("--output", metavar="PATH", help="Write a new file, never overwrite")
        output.add_argument("--in-place", action="store_true", help="Explicitly replace source file")
        output.add_argument("--output-dir", metavar="PATH", help="Folder: create a new output directory")
    else:
        parser.set_defaults(output=None, in_place=False, output_dir=None)


def _add_cleanup_options(parser: argparse.ArgumentParser) -> None:
    _config_argument(parser)
    parser.add_argument("input", nargs="?", default="-", help="UTF-8 file or - for stdin")
    parser.add_argument("--report", action="store_true", help="Print transformation counts to stderr")
    parser.add_argument("--json", action="store_true", help="Machine-readable preview/check report")
    parser.add_argument("--preset", choices=PRESET_NAMES, default=argparse.SUPPRESS,
                        help="Select a named cleanup recipe")
    _toggle(parser, "--repair-mojibake", "--no-repair-mojibake", "repair_mojibake",
            "Attempt reversible mojibake repair; preview to verify")
    parser.add_argument("--no-rules", action="store_true", help="Ignore config literal rules")
    _toggle(parser, "--normalize-newlines", "--keep-newlines", "normalize_newlines")
    _toggle(parser, "--remove-leading-bom", "--keep-bom", "remove_leading_bom")
    _toggle(parser, "--nfc", "--no-nfc", "normalize_nfc", "Canonical Unicode normalization")
    _toggle(parser, "--spaces", "--no-spaces", "replace_nonbreaking_spaces", "Replace nonbreaking spaces")
    _toggle(parser, "--zero-width-space", "--no-zero-width-space", "remove_zero_width_space", "Remove U+200B only")
    _toggle(parser, "--controls", "--no-controls", "remove_controls", "Remove C0/C1 controls except tab and line breaks")
    _toggle(parser, "--bidi-controls", "--no-bidi-controls", "remove_bidi_controls", "Remove directional marks/controls; may alter display")
    _toggle(parser, "--trim", "--no-trim", "trim_line_endings", "Trim trailing ASCII spaces and tabs; may alter Markdown")


def _changes_payload(result: CleanReport | PreviewReport) -> dict[str, object]:
    return {"changed": result.changed, "changes": [asdict(c) for c in result.changes]}


def _write_changes(result: CleanReport | PreviewReport, as_json: bool) -> None:
    if as_json:
        _write(json.dumps(_changes_payload(result), ensure_ascii=True, indent=2) + "\n")
    else:
        lines = ["Changes needed:" if result.changed else "No changes needed."]
        lines.extend(f"{change.operation}: {change.count}" for change in result.changes)
        _write("\n".join(lines) + "\n")


def _write_folder_scan(payload: dict[str, object], as_json: bool) -> None:
    if as_json:
        _write(json.dumps(payload, ensure_ascii=True, indent=2) + "\n")
        return
    lines = []
    for item in payload["files"]:
        report = item["report"]
        lines.append(f"{item['path']!r}: {report['total']} findings; {report['warnings']} warnings")
        for finding in report["findings"]:
            lines.append(f"  {finding['line']}:{finding['column']} {finding['codepoint']} "
                         f"{finding['kind']} [{finding['severity']}]")
        if report["truncated"]:
            lines.append(f"  Showing {len(report['findings'])} of {report['total']}")
    for item in payload["errors"]:
        lines.append(f"{item['path']!r}: error: {item['error']}")
    lines.append(f"{len(payload['files'])} scanned; {len(payload['errors'])} errors; "
                 f"{payload['total']} findings; {payload['warnings']} warnings")
    _write("\n".join(lines) + "\n")


def _write_file_payload(payload: dict[str, object], as_json: bool) -> None:
    if as_json:
        _write(json.dumps(payload, ensure_ascii=True, indent=2) + "\n")
        return
    results = payload.get("files", [payload])
    lines = []
    for item in results:
        lines.append(f"{item['source']!r}: " + ("changes needed" if item["changed"] else "no changes needed"))
        lines.extend(f"  {change['operation']}: {change['count']}" for change in item["changes"])
        lines.extend(f"  {note}" for note in item["notes"])
    for item in payload.get("errors", []):
        lines.append(f"{item['path']!r}: error: {item['error']}")
    for item in payload.get("skipped", []):
        lines.append(f"{item['path']!r}: skipped: {item['reason']}")
    if "files" in payload:
        lines.append(f"{len(results)} planned/checked; {len(payload['written'])} written; "
                     f"{len(payload['errors'])} errors; {len(payload['skipped'])} skipped")
        if payload["preflight_failed"]:
            lines.append("Preflight failed: no output directory was created.")
        if payload["partial_output"]:
            lines.append("PARTIAL OUTPUT: earlier written files remain; later files were not written.")
    _write("\n".join(lines) + "\n")


def _build_recipe(args: argparse.Namespace, config: dict[str, object]) -> Recipe:
    selected = getattr(args, "preset", config.get("preset", "safe"))
    base = get_preset(selected)
    options = asdict(base.options)
    for key in options:
        if key in config:
            options[key] = config[key]
        if hasattr(args, key):
            options[key] = getattr(args, key)
    repair = getattr(args, "repair_mojibake", config.get("repair_mojibake", base.repair_mojibake))
    rules = () if args.no_rules else tuple(LiteralRule(**rule) for rule in config.get("rules", ()))
    return Recipe(CleanOptions(**options), repair, rules)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="textclinic", description="Inspect and gently clean Unicode text."
    )
    parser.add_argument("--version", action="version", version=__version__)
    _config_argument(parser)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("scan", help="Inspect text without modifying it")
    _config_argument(inspect)
    inspect.add_argument("input", nargs="?", default="-", help="UTF-8 file or - for stdin")
    _toggle(inspect, "--json", "--no-json", "json", "Machine-readable report")
    _toggle(inspect, "--advanced", "--no-advanced", "advanced", "Opt-in contextual Unicode inspection (8 MiB maximum)")
    inspect.add_argument("--max-findings", type=_nonnegative, default=argparse.SUPPRESS)
    inspect.add_argument("--fail-on", choices=("warning", "any", "never"), default=argparse.SUPPRESS)
    inspect.add_argument("--no-recursive", action="store_true", help="Folder: skip subdirectories")
    cleanup = commands.add_parser("clean", help="Write cleaned text to stdout")
    _add_cleanup_options(cleanup)
    _add_file_options(cleanup, writing=True)
    mode = cleanup.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Report whether changes are needed; write no text")
    mode.add_argument("--preview", action="store_true", help="Show transformation counts without writing cleaned text")
    mode.add_argument("--dry-run", action="store_true", help="Preview explicit file or folder processing without writes")
    checker = commands.add_parser("check", help="Check whether selected cleanup would change text")
    _add_cleanup_options(checker)
    _add_file_options(checker, writing=False)
    checker.set_defaults(check=True, preview=False, dry_run=False)
    args = parser.parse_args(argv)
    try:
        folder = args.input != "-" and Path(args.input).is_dir()
    except OSError as exc:
        print(f"textclinic: {str(exc)!r}", file=sys.stderr)
        return 2
    if args.no_recursive and not folder:
        parser.error("--no-recursive requires a directory input")
    if args.command != "scan":
        file_mode = folder or args.dry_run or args.output is not None or args.in_place or args.output_dir is not None or args.csv_column is not None or args.json_values
        if args.input == "-" and file_mode:
            parser.error("file output and structured options require a file or directory input")
        if args.check and (args.output is not None or args.in_place or args.output_dir is not None):
            parser.error("check cannot select an output destination")
        if folder and (args.output is not None or args.in_place):
            parser.error("folder cleaning requires --output-dir; folder in-place is not supported")
        if not folder and args.output_dir is not None:
            parser.error("--output-dir requires a directory input")
        if args.command == "clean" and args.json and not (args.preview or args.check or file_mode):
            parser.error("clean --json requires --preview, --check or explicit file mode")
    try:
        configuration = load_config(args.config) if hasattr(args, "config") else {"scan": {}, "clean": {}}
    except ConfigError as exc:
        print(f"textclinic: {exc}", file=sys.stderr)
        return 2

    try:
        if args.command == "scan":
            scan_options = {"max_findings": 1000, "fail_on": "warning", "json": False, "advanced": False}
            scan_options.update(configuration["scan"])
            for key in scan_options:
                if hasattr(args, key):
                    scan_options[key] = getattr(args, key)
            if folder:
                payload = scan_folder(Path(args.input), max_findings=scan_options["max_findings"],
                                      advanced=scan_options["advanced"], recursive=not args.no_recursive)
                _write_folder_scan(payload, scan_options["json"])
                if payload["errors"]:
                    return 2
                return int((scan_options["fail_on"] == "warning" and payload["warnings"] > 0)
                           or (scan_options["fail_on"] == "any" and payload["total"] > 0))
            if scan_options["advanced"]:
                from .advanced import scan_advanced
                report = scan_advanced(_input(args.input, max_bytes=_MAX_WHOLE_INPUT_BYTES),
                                       max_findings=scan_options["max_findings"])
            else:
                report = _scan_input(args.input, scan_options["max_findings"])
            if scan_options["json"]:
                payload = asdict(report)
                payload["truncated"] = report.truncated
                _write(json.dumps(payload, ensure_ascii=True, indent=2) + "\n")
            else:
                lines = [
                    f"{f.line}:{f.column} {f.codepoint} {f.kind} [{f.severity}]"
                    for f in report.findings
                ]
                lines.append(f"{report.total} findings; {report.warnings} warnings")
                if report.truncated:
                    lines.append(f"Showing {len(report.findings)} of {report.total}")
                _write("\n".join(lines) + "\n")
            return int(
                (scan_options["fail_on"] == "warning" and report.warnings > 0)
                or (scan_options["fail_on"] == "any" and report.total > 0)
            )
        recipe = _build_recipe(args, configuration["clean"])
        if file_mode:
            if folder:
                payload = clean_folder(Path(args.input), recipe=recipe, output_dir=args.output_dir,
                                       dry_run=args.preview or args.dry_run or args.check,
                                       csv_columns=args.csv_column, json_values=args.json_values,
                                       recursive=not args.no_recursive)
            else:
                payload = clean_one(Path(args.input), recipe=recipe, destination=args.output,
                                    overwrite=args.in_place, dry_run=args.preview or args.dry_run or args.check,
                                    csv_columns=args.csv_column, json_values=args.json_values)
            if args.report:
                print(json.dumps(payload, ensure_ascii=True), file=sys.stderr)
            if not (args.command == "clean" and args.check and not args.json and not folder):
                _write_file_payload(payload, args.json)
            if payload.get("errors"):
                return 2
            return int(args.check and payload["changed"])
        if recipe.repair_mojibake or recipe.rules:
            result = preview(_input(args.input, max_bytes=_MAX_WHOLE_INPUT_BYTES), recipe)
        else:
            result = clean(_input(args.input), recipe.options)
        if args.report:
            print(json.dumps(_changes_payload(result)), file=sys.stderr)
        if args.preview or args.command == "check" or (args.check and args.json):
            _write_changes(result, args.json)
        if args.check:
            return int(result.changed)
        if args.preview:
            return 0
        _write(result.text)
        return 0
    except (OSError, UnicodeError, ValueError) as exc:
        # repr escapes untrusted path/control characters in diagnostics.
        print(f"textclinic: {str(exc)!r}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
