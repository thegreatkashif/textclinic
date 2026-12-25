import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class HookTests(unittest.TestCase):
    def invoke(self, args, directory, **env):
        return subprocess.run(
            [sys.executable, "-m", "textclinic.hook", *args],
            cwd=directory, env={**os.environ, **env},
            capture_output=True, text=True,
        )

    def test_multiple_files_exit_statuses_and_no_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            normal = root / "space name.txt"
            warn = root / "-warning.txt"
            normal.write_bytes("می\u200cروم 👩\u200d💻".encode())
            warn.write_bytes(b"in\xe2\x80\x8bvoice")
            before = [normal.read_bytes(), warn.read_bytes()]
            result = self.invoke(["--", normal.name, warn.name], directory)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn("U+200B", result.stdout)
            self.assertIn("U+200C", result.stdout)
            self.assertEqual(self.invoke(["--fail-on", "never", "--", normal.name, warn.name], directory).returncode, 0)
            self.assertEqual(self.invoke(["--", normal.name], directory).returncode, 0)
            self.assertEqual(self.invoke(["--fail-on", "any", "--", normal.name], directory).returncode, 1)
            self.assertEqual([normal.read_bytes(), warn.read_bytes()], before)

    def test_action_paths_are_literal_and_contained(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            file = root / "space and dollar $x.txt"
            file.write_text("hello", encoding="utf-8")
            env = {"GITHUB_WORKSPACE": directory, "TEXTCLINIC_PATHS": file.name}
            self.assertEqual(self.invoke(["--paths-env"], directory, **env).returncode, 0)
            env["TEXTCLINIC_PATHS"] = "../outside"
            self.assertEqual(self.invoke(["--paths-env"], directory, **env).returncode, 2)
            env["TEXTCLINIC_PATHS"] = str(file)
            self.assertEqual(self.invoke(["--paths-env"], directory, **env).returncode, 2)
            env["TEXTCLINIC_PATHS"] = ""
            self.assertEqual(self.invoke(["--paths-env"], directory, **env).returncode, 2)

    def test_io_and_decode_failures_have_priority(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "warn").write_text("\u200b", encoding="utf-8")
            (root / "invalid").write_bytes(b"\xff")
            result = self.invoke(["warn", "missing", "invalid"], directory)
            self.assertEqual(result.returncode, 2)
            self.assertIn("U+200B", result.stdout)
            self.assertIn("textclinic:", result.stderr)
