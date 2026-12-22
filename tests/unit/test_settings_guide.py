"""Every setting says what it does, and operators can ask for it."""
from dataclasses import fields
from pathlib import Path
import tempfile
import unittest

from rag_developer_kit.cli import _explain
from rag_developer_kit.config import Settings, _ENV_KEYS
from rag_developer_kit.errors import ConfigurationError
from rag_developer_kit.settings_guide import GUIDE, explained


class GuideTests(unittest.TestCase):
    def settings(self, **values):
        with tempfile.TemporaryDirectory() as root:
            return Settings.load(dotenv_path=Path(root) / "none", environ={}, explicit={"data_dir": root, **values})

    def test_every_setting_is_explained_once_and_nothing_else_is(self):
        named = [name for _, _, items in GUIDE for name in items]
        self.assertEqual(len(named), len(set(named)))
        self.assertEqual(set(named), {item.name for item in fields(Settings)})
        self.assertEqual(set(named), set(_ENV_KEYS.values()), "Each one can also be set in the environment")
        for name, text in explained().items():
            with self.subTest(setting=name):
                self.assertGreater(len(text), 12)
                self.assertTrue(text.endswith("."))

    def test_one_setting_is_explained_with_its_present_value(self):
        shown = _explain(self.settings(chunk_size=900), "chunk_size")
        for part in ("longest passage", "900", "RAGDEV_CHUNK_SIZE"):
            self.assertIn(part, shown)
        self.assertIn("chunk_size", _explain(self.settings(), "RAGDEV_CHUNK_SIZE"))
        self.assertIn("graph_search", _explain(self.settings(), ""))
        with self.assertRaisesRegex(ConfigurationError, "chunk_size"):
            _explain(self.settings(), "chunk")

    def test_a_secret_is_never_shown(self):
        shown = _explain(self.settings(facts_api_key="not-a-real-key", facts_base_url="https://m.example.test/v1",
                                       facts_model="m"), "facts_api_key")
        self.assertNotIn("not-a-real-key", shown)
        self.assertIn("configured", shown)

    def test_every_value_shown_to_an_operator_is_in_the_diagnostics(self):
        hidden = {"redis_password"}
        self.assertEqual({item.name for item in fields(Settings)} - set(self.settings().diagnostics()) - hidden, set())

    def test_own_instructions_are_limited_text(self):
        self.assertEqual(self.settings(answer_instructions="  Answer in Hindi.\n").answer_instructions, "Answer in Hindi.")
        for wrong in ({"answer_instructions": "x" * 4001}, {"facts_instructions": ["a"]}, {"text_splitter": "../x"},
                      {"file_readers": "html,html"}, {"file_readers": "Has Space"}):
            with self.subTest(wrong=wrong), self.assertRaises(ConfigurationError):
                self.settings(**wrong)


if __name__ == "__main__":
    unittest.main()
