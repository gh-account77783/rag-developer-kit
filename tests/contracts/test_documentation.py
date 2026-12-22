"""The published reference covers the running app, and tutorials exercise the public clients."""
import argparse
from dataclasses import fields
import json
import unittest

from rag_developer_kit.cli import _parser
from rag_developer_kit.config import Settings
from tests.contracts.test_python_client import ClientCase
from tests.support.paths import REPOSITORY

DOCS = REPOSITORY / "documentation"


class ReferenceTests(unittest.TestCase):
    def test_every_command_and_setting_is_documented(self):
        commands = (DOCS / "commands.md").read_text(encoding="utf-8")
        settings = (DOCS / "settings.md").read_text(encoding="utf-8")
        for action in _parser()._actions:
            if isinstance(action, argparse._SubParsersAction):
                for command in action.choices:
                    self.assertIn(f"## ragdev {command}\n", commands)
        for setting in fields(Settings):
            self.assertIn(f"| `{setting.name}`<br>", settings)

    def test_generated_files_match_the_public_interfaces(self):
        from tools.build_reference import reference
        for name, text in reference().items():
            with self.subTest(name=name):
                self.assertEqual((DOCS / name).read_text(encoding="utf-8"), text,
                                 "Run python tools/build_reference.py")


class DocumentationExamples(ClientCase):
    def test_each_live_route_has_an_example_and_response(self):
        live = self.client.get("/v1/openapi.json").json()
        saved = json.loads((DOCS / "openapi.json").read_text(encoding="utf-8"))
        self.assertEqual(live["paths"], saved["paths"])
        reference = (DOCS / "API.md").read_text(encoding="utf-8")
        for path, methods in live["paths"].items():
            for method in methods:
                section = reference.split(f"## {method.upper()} /v1{path}\n", 1)[1].split("\n## ", 1)[0]
                for label in ("Request", "Response", "Errors"):
                    self.assertIn(label, section, path)
        self.assertIn("GET /v1/openapi.json", reference)
