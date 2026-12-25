# Contributing to TextClinic

Small, reproducible bug fixes, regression tests, and multilingual examples
are welcome. Please explain the user problem and expected behavior. Use
synthetic text rather than real personal records, documents, or credentials.
For vulnerabilities, follow [the security policy](SECURITY.md).

## Development and verification

TextClinic supports Python 3.10 through 3.14 on Linux, macOS and Windows.
The current cross-platform CI matrix samples Python 3.10, 3.12 and 3.14 on all
three platforms; the intervening versions are supported but not exercised
in every run. For a platform- or version-specific change, test that target
explicitly or state what could not be verified.

```sh
python -m venv .venv
# Activate .venv with the command for your platform and shell.
python -m pip install -e .
python -m unittest discover -s tests -v
python -m textclinic --version
python tests/compare.py
python benchmarks/benchmark.py
```

The browser parity tests require Node.js. The benchmark and Python tests
use only the standard library and the installed TextClinic package.
Network access may be needed to acquire build or development tools; do not
add required runtime dependencies or telemetry. Verify offline behavior
and a fresh installed package when changing the CLI or API.

When adding a change:

- Add a regression test that checks expected behavior, not just execution.
- Preserve Unicode code points and meaningful joiners unless the user
  explicitly selected an appropriate transformation.
- For scanning, cover code-point offsets, line/column positions, truncated
  detail versus complete counts, and decoded chunk boundaries.
- Keep browser behavior aligned with Python where supported, and document
  any Unicode database differences.
- Do not add unnecessary network calls or in-place file rewriting.
- Include documentation for any changed options, return values, exit codes
  or behavior. Report which platform and Python version were tested.
- Review automated or AI-assisted edits yourself; disclose material
  assistance honestly. Avoid drive-by or count-padding contributions.

## Versioning and release policy

Versions use the familiar MAJOR.MINOR.PATCH form. The project is currently
pre-1.0 and APIs may evolve; notably incompatible changes must be documented
and signaled with a minor version bump before 1.0. Increment the patch
version for backward-compatible fixes, the minor version for new
functionality (or clearly documented pre-1.0 breaking changes), and the major
version for incompatible changes after 1.0. Aim to preserve CLI flags,
documented APIs, and output schemas wherever possible.

Before publishing a release:

1. Prepare user-facing [changelog](CHANGELOG.md) entries, update the version
   in both `pyproject.toml` and `src/textclinic/__init__.py`, and align any
   exact-version assertions and publishing workflow.
2. Run the complete supported CI matrix plus applicable browser parity and
   offline tests. Compare benchmarks for performance-sensitive changes under
   equivalent conditions; do not treat one machine's time as a universal
   performance guarantee.
3. Build the wheel and source distribution and check their metadata. Install
   both independently into fresh environments, verify import, CLI version,
   tests and lack of required runtime dependencies.
4. Publish the verified artifact set using the repository's trusted
   publishing process, then verify the PyPI version and matching GitHub tag,
   release artifacts and checksums. Never overwrite or quietly replace an
   existing published version; make the correction in a new release.
