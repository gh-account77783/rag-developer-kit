"""The command alias must install the matching server without shadowing its command."""
import tomllib
import unittest

from tests.support.paths import REPOSITORY


class DistributionTests(unittest.TestCase):
    def test_packages_ship_one_version_and_one_ragdev_command(self):
        with (REPOSITORY / "pyproject.toml").open("rb") as source:
            server = tomllib.load(source)["project"]
        with (REPOSITORY / "clients/python/pyproject.toml").open("rb") as source:
            client = tomllib.load(source)["project"]
        with (REPOSITORY / "packages/ragdev/pyproject.toml").open("rb") as source:
            alias = tomllib.load(source)
        self.assertEqual(server["name"], "rag-developer-kit")
        self.assertIn("ragdev", server["scripts"])
        self.assertEqual(client["name"], "rag-developer-kit-client")
        self.assertEqual(client["license"], "Apache-2.0")
        self.assertEqual(client["version"], server["version"])
        self.assertEqual(alias["project"]["name"], "ragdev")
        self.assertEqual(alias["project"]["version"], server["version"])
        self.assertEqual(alias["project"]["dependencies"], ["rag-developer-kit==" + server["version"]])
        self.assertNotIn("scripts", alias["project"])
        self.assertEqual(alias["tool"]["setuptools"]["packages"], [])
