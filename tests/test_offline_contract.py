"""Verify installed runtime contract without contacting an external host."""

import json
import subprocess
import sys
import unittest


# Python audit hooks deny Python socket creation before importing TextClinic.
# An unexpected network attempt is a deterministic test failure, not a real request.
_AUDIT = """
import sys

def deny_socket(event, args):
    if event.startswith("socket."):
        raise AssertionError("unexpected network operation: " + event)

sys.addaudithook(deny_socket)
"""


class OfflineContractTests(unittest.TestCase):
    def run_offline(self, program, *args, data=b""):
        return subprocess.run(
            [sys.executable, "-c", _AUDIT + program, *args],
            input=data,
            capture_output=True,
            check=False,
        )

    def test_installed_api_has_no_required_dependencies_or_socket_calls(self):
        result = self.run_offline("""
from importlib.metadata import metadata, requires
from textclinic import CleanOptions, clean, scan, scan_chunks

requirements = requires("textclinic") or ()
extras = metadata("textclinic").get_all("Provides-Extra") or ()
pandas_optional = False
for item in requirements:
    requirement, separator, marker = item.partition(";")
    # Runtime contract: every advertised dependency must be guarded by
    # an explicit bookended extra-only marker, not merely a Python/OS marker.
    compact_marker = "".join(marker.split())
    matching = [
        extra for extra in extras
        if compact_marker in (f'extra=="{extra}"', f"extra=='{extra}'")
    ]
    assert separator and len(matching) == 1, item
    if requirement.strip().lower().startswith("pandas"):
        assert matching == ["pandas"]
        pandas_optional = True
if "pandas" in extras:
    assert pandas_optional
text = "in\\u200bvoice می\\u200cروم 👩\\u200d💻"
report = scan(text)
assert report.total == 3
assert report.warnings == 1
assert scan_chunks(iter(text)) == report
assert clean(text, CleanOptions(remove_zero_width_space=True)).text == "invoice می\\u200cروم 👩\\u200d💻"
""")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_cli_reads_and_cleans_stdin_without_sockets(self):
        entry = """
import runpy
sys.argv[0] = "textclinic"
runpy.run_module("textclinic", run_name="__main__")
"""
        raw = "in\u200bvoice 👩\u200d💻".encode("utf-8")
        inspected = self.run_offline(entry, "scan", "--json", "-", data=raw)
        self.assertEqual(inspected.returncode, 1, inspected.stderr)
        self.assertEqual(json.loads(inspected.stdout)["total"], 2)
        cleaned = self.run_offline(entry, "clean", "--zero-width-space", "-", data=raw)
        self.assertEqual(cleaned.returncode, 0, cleaned.stderr)
        self.assertEqual(cleaned.stdout.decode("utf-8"), "invoice 👩\u200d💻")


if __name__ == "__main__":
    unittest.main()
