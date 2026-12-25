# Security policy

## Supported releases

TextClinic is under active development. Security fixes target the latest
published release. Older releases do not have a guaranteed backport window;
upgrade to the latest version before reporting if practical.

## Report a vulnerability responsibly

For a suspected vulnerability in TextClinic itself, use GitHub's [Security
tab](https://github.com/thegreatkashif/textclinic/security). If the private
**Report a vulnerability** option is available, use it rather than opening
a public issue.

If private reporting is not available, open a minimal issue in this repository
requesting a private reporting channel. Do **not** include vulnerability
details, exploit code, sensitive filenames, credentials, or private text in
that issue. Wait for a maintainer to provide a private channel before sending
details.

In your private report, include the affected version, Python version and
operating system (or browser version), expected versus observed behavior,
impact, and a small synthetic reproducer. Avoid real user documents and export
data. Please coordinate disclosure with the maintainer and allow time for
investigation. No response time is guaranteed.

Non-security bugs can be filed in [Issues](https://github.com/thegreatkashif/textclinic/issues)
with a minimal synthetic example.

## Scope and limitations

TextClinic's installed Python library and CLI run locally with no required
third-party runtime dependencies, telemetry, or network requests. Installing
or updating from a package index may require a network connection. The
self-contained browser playground inspects and cleans locally; opening its
hosted page still makes a request to the hosting service.

Unicode findings are observations, not evidence of malicious content.
TextClinic is not a comprehensive spoofing detector or an HTML, SQL, shell,
filename, or formula-injection sanitizer. Cleanup is opt-in except for the
documented leading BOM and newline handling; never transform sensitive or
byte-exact values unless the application's policy permits it.
