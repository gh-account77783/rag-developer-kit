"""Contracts across the 0.1 to 0.2 name change."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir

from tests.contracts.test_api import ApiCase
from tests.contracts.test_app_isolation import QUESTION


class UpgradeNames(unittest.TestCase):
    def test_previous_installation_preserves_defaults_and_prefers_new_settings(self):
        from rag_developer_kit.config import Settings

        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            Path("graphmind.toml").write_text('[graphmind]\nenabled_engines=["graphmind"]\nchunk_size=900\n')
            with self.assertWarnsRegex(FutureWarning, "ragdev"):
                previous = Settings.load(environ={"GRAPHMIND_MAX_PDF_PAGES": "111"})
            self.assertEqual(previous.enabled_engines, ("graph",))
            self.assertEqual(previous.chunk_size, 900)
            self.assertEqual(previous.max_pdf_pages, 111)
            self.assertEqual(previous.data_dir.resolve(), (Path.cwd() / ".graphmind-data").resolve())
            self.assertEqual(previous.collection_name, "graphmind_chunks")
            self.assertEqual(previous.identity_browser_client_id, "graphmind-web")
            Path("ragdev.toml").write_text('[ragdev]\nchunk_size=800\n')
            with self.assertWarnsRegex(FutureWarning, "RAGDEV_"):
                current = Settings.load(environ={"GRAPHMIND_MAX_PDF_PAGES": "99", "RAGDEV_MAX_PDF_PAGES": "101"})
            self.assertEqual(current.max_pdf_pages, 101)
            self.assertEqual(current.chunk_size, 800)
            self.assertEqual(current.identity_browser_client_id, "ragdev-web")

    def test_index_identity_matches_a_saved_01_recipe(self):
        from rag_developer_kit.rag.components.index_contracts import IndexRecipe

        raw = '{"configuration":{"size":512},"engine_id":"graphmind","revision":"dense-v1","schema_version":1}'
        recipe = IndexRecipe.create("graph", "dense-v1", {"size": 512})
        self.assertEqual(recipe.serialized, raw)
        self.assertEqual(IndexRecipe.deserialize(raw), recipe)

    def test_deprecated_imports_and_command_share_the_same_types(self):
        command = """from graphmind import Settings
from graphmind.config import Settings as Old
from rag_developer_kit.config import Settings as New
assert Settings is Old is New
from graphmind.cli import main
main(["--help"])"""
        result = subprocess.run([sys.executable, "-B", "-c", command], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("deprecated", result.stderr)
        self.assertIn("ragdev", result.stdout)


class EngineAliases(ApiCase):
    def test_current_and_previous_engine_only_see_the_callers_collection(self):
        for route in ("/answer", "/search"):
            for engine in ("graph", "graphmind"):
                response = self.call("POST", route, json={"question": QUESTION, "engine_id": engine})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertIn("ORCHID", response.text)
                self.assertNotIn("MAGNOLIA", response.text)
                if engine == "graphmind":
                    self.assertIn("deprecated", response.headers["warning"])
            self.assert_error(self.call("POST", route, json={"question": QUESTION, "engine_id": "unsupported"}),
                              422, "invalid_request")
