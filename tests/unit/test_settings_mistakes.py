"""Mistakes in the settings file are named before anything uses it."""
import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile
import unittest

from rag_developer_kit import cli
from rag_developer_kit.config import Settings
from rag_developer_kit.errors import ConfigurationError


class SettingsMistakeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.file = Path(temporary.name) / "reader.toml"

    def refused(self, text, message):
        self.file.write_text(text, encoding="utf-8")
        with self.subTest(text=text), self.assertRaisesRegex(ConfigurationError, message):
            Settings.load(config_path=self.file, environ={})

    def test_a_setting_outside_its_section_is_refused_instead_of_ignored(self):
        self.refused('chunk_size = 900\n[ragdev]\nchunk_overlap = 90\n', r"chunk_size.*below the line \[ragdev\]")
        self.refused('[ragdev]\nchunk_overlap = 90\n[more]\nchunk_size = 900\n', r"more.*below the line \[ragdev\]")
        self.file.write_text("chunk_size = 900\n", encoding="utf-8")  # A file without any section stays valid.
        self.assertEqual(Settings.load(config_path=self.file, environ={}).chunk_size, 900)

    def test_a_misspelt_setting_is_named_with_the_nearest_one(self):
        self.refused("[ragdev]\nchunk_sise = 900\n", 'no setting "chunk_sise". Did you mean "chunk_size"')
        self.refused("[ragdev]\nzzz = 1\n", 'no setting "zzz"$')
        self.refused("[ragdev]\nchunk_size = \n", "line 2")

    def command(self, text):
        self.file.write_text(text, encoding="utf-8")
        output, said = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(said):
            try:
                cli.main(["--config", str(self.file), "--data-dir", str(self.file.parent / "data"), "config", "--check"])
                code = 0
            except SystemExit as exc:
                code = exc.code
        return code, output.getvalue(), said.getvalue()

    def test_the_check_also_loads_own_readers_and_opens_no_store(self):
        code, output, _ = self.command("[ragdev]\nchunk_size = 900\n")
        self.assertEqual((code, output), (0, "The settings are in order.\n"))
        code, _, said = self.command('[ragdev]\nfile_readers = ["absent"]\n')
        self.assertEqual(code, 2)
        self.assertIn("absent", json.loads(said)["message"])
        self.assertFalse((self.file.parent / "data" / "metadata.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
