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
from .core import CleanOptions, ScanReport, clean, scan_chunks


def _input(path: str) -> str:
    raw = sys.stdin.buffer.read() if path == "-" else Path(path).read_bytes()
    return raw.decode("utf-8", errors="strict")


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="textclinic", description="Inspect and gently clean Unicode text."
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("scan", help="Inspect text without modifying it")
    inspect.add_argument("input", nargs="?", default="-", help="UTF-8 file or - for stdin")
    inspect.add_argument("--json", action="store_true", help="Machine-readable report")
    inspect.add_argument("--max-findings", type=_nonnegative, default=1000)
    inspect.add_argument("--fail-on", choices=("warning", "any", "never"), default="warning")
    cleanup = commands.add_parser("clean", help="Write cleaned text to stdout")
    cleanup.add_argument("input", nargs="?", default="-", help="UTF-8 file or - for stdin")
    cleanup.add_argument("--check", action="store_true", help="Report whether changes are needed; write no text")
    cleanup.add_argument("--report", action="store_true", help="Print transformation counts to stderr")
    cleanup.add_argument("--keep-newlines", action="store_true")
    cleanup.add_argument("--keep-bom", action="store_true")
    cleanup.add_argument("--nfc", action="store_true", help="Canonical Unicode normalization")
    cleanup.add_argument("--spaces", action="store_true", help="Replace nonbreaking spaces with ASCII space")
    cleanup.add_argument("--zero-width-space", action="store_true", help="Remove U+200B only")
    cleanup.add_argument("--controls", action="store_true", help="Remove C0/C1 controls except tab and line breaks")
    cleanup.add_argument("--bidi-controls", action="store_true", help="Remove directional marks/controls; may alter display")
    cleanup.add_argument("--trim", action="store_true", help="Trim trailing ASCII spaces and tabs; may alter Markdown")
    args = parser.parse_args(argv)

    try:
        if args.command == "scan":
            report = _scan_input(args.input, args.max_findings)
            if args.json:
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
                (args.fail_on == "warning" and report.warnings > 0)
                or (args.fail_on == "any" and report.total > 0)
            )
        result = clean(
            _input(args.input),
            CleanOptions(
                normalize_newlines=not args.keep_newlines,
                remove_leading_bom=not args.keep_bom,
                normalize_nfc=args.nfc,
                replace_nonbreaking_spaces=args.spaces,
                remove_zero_width_space=args.zero_width_space,
                remove_controls=args.controls,
                remove_bidi_controls=args.bidi_controls,
                trim_line_endings=args.trim,
            ),
        )
        if args.report:
            print(json.dumps({"changed": result.changed, "changes": [asdict(c) for c in result.changes]}), file=sys.stderr)
        if args.check:
            return int(result.changed)
        _write(result.text)
        return 0
    except (OSError, UnicodeError) as exc:
        # repr escapes untrusted path/control characters in diagnostics.
        print(f"textclinic: {str(exc)!r}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
