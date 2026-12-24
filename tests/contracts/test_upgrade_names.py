"""What is left of the names from 0.1."""
from pathlib import Path
import tempfile
import unittest
from contextlib import chdir

from rag_developer_kit.config import Settings
from rag_developer_kit.errors import ConfigurationError
from tests.contracts.test_api import ApiCase
from tests.contracts.test_app_isolation import QUESTION


class UpgradeNames(unittest.TestCase):
    """The names from 0.1 are gone since 0.4. None is passed over in silence, and data from then can still be opened."""

    def refused(self, said, **options):
        with self.assertRaisesRegex(ConfigurationError, said) as caught:
            Settings.load(**{"environ": {}, **options})
        return str(caught.exception)

    def test_an_old_settings_file_is_refused_with_the_lines_that_keep_its_data(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            Path("graphmind.toml").write_text("[graphmind]\nchunk_size = 900\n")
            self.refused("Rename graphmind.toml to ragdev.toml")
            text = Path("graphmind.toml").read_text() + 'collection_name = "mine"\n'
            Path("graphmind.toml").rename("ragdev.toml").write_text(text)
            said = self.refused("now called \\[ragdev\\]")
            self.assertNotIn("collection_name", said)  # Named already.
            Path("ragdev.toml").write_text(text.replace("[graphmind]", "[ragdev]") + said.partition(":\n")[2])
            settings = Settings.load(environ={})
            self.assertEqual((settings.chunk_size, settings.collection_name), (900, "mine"))
            self.assertEqual(settings.data_dir.resolve(), (Path.cwd() / ".graphmind-data").resolve())
            self.assertEqual((settings.identity_browser_client_id, settings.identity_write_scope), ("graphmind-web", "graphmind:write"))

    def test_an_old_variable_is_named_and_not_ignored(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            self.refused("GRAPHMIND_MAX_PDF_PAGES: these names", environ={"GRAPHMIND_MAX_PDF_PAGES": "9"})
            Path(".env").write_text("GRAPHMIND_CHUNK_SIZE=900\n")
            self.refused("GRAPHMIND_CHUNK_SIZE")
            Path(".env").unlink()
            Settings.load(environ={"GRAPHMIND_SOMETHING_ELSE": "1"})  # Another program's.

    def test_data_from_then_is_never_left_behind_without_a_word(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            Path(".graphmind-data").mkdir()
            self.refused('data_dir = ".graphmind-data"')
            Settings.load(environ={"RAGDEV_DATA_DIR": "elsewhere"})

    def test_index_identity_matches_a_saved_01_recipe(self):
        from rag_developer_kit.rag.components.index_contracts import IndexRecipe

        raw = '{"configuration":{"size":512},"engine_id":"graphmind","revision":"dense-v1","schema_version":1}'
        recipe = IndexRecipe.create("graph", "dense-v1", {"size": 512})
        self.assertEqual(recipe.serialized, raw)
        self.assertEqual(IndexRecipe.deserialize(raw), recipe)


class EngineNames(ApiCase):
    def test_only_the_current_engine_name_is_known(self):
        for route in ("/answer", "/search"):
            self.assertEqual(self.call("POST", route, json={"question": QUESTION, "engine_id": "graph"}).status_code, 200)
            for engine in ("graphmind", "unsupported"):
                self.assert_error(self.call("POST", route, json={"question": QUESTION, "engine_id": engine}), 422, "invalid_request")
