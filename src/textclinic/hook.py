"""Read-only multi-file scan used by pre-commit and GitHub Actions."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

from .cli import main as cli_main


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scan multiple UTF-8 text files")
    parser.add_argument("--fail-on", choices=("warning", "any", "never"), default="warning")
    parser.add_argument("--max-findings", type=int, default=1000)
    parser.add_argument(
        "--paths-env",
        action="store_true",
        help="Read newline-separated relative workspace paths from TEXTCLINIC_PATHS",
    )
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args(argv)
    if args.max_findings < 0:
        parser.error("--max-findings must be nonnegative")
    if args.paths_env:
        if args.paths:
            parser.error("cannot combine paths with --paths-env")
        paths = os.environ.get("TEXTCLINIC_PATHS", "").splitlines()
        paths = [path for path in paths if path]
        workspace = Path(os.environ.get("GITHUB_WORKSPACE", os.getcwd())).resolve()
        resolved = []
        for path in paths:
            candidate = Path(path)
            if candidate.is_absolute():
                parser.error("workspace paths must be relative")
            try:
                full = (workspace / candidate).resolve()
                full.relative_to(workspace)
            except (OSError, RuntimeError, ValueError):
                parser.error("workspace paths must remain within the workspace")
            resolved.append(str(full))
        paths = resolved
    else:
        paths = [os.path.abspath(path) for path in args.paths]
    if not paths:
        parser.error("at least one file path is required")
    status = 0
    for path in paths:
        # Render paths safely, including control characters and leading dashes.
        print(f"Scanning {ascii(path)}", file=sys.stdout, flush=True)
        if not Path(path).is_file():
            print(f"textclinic: not a regular file: {ascii(path)}", file=sys.stderr)
            status = 2
            continue
        status = max(status, cli_main([
            "scan", "--fail-on", args.fail_on,
            "--max-findings", str(args.max_findings), "--", path,
        ]))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
