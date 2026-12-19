"""Checks for the offline image notice collector."""
import json
from pathlib import Path
import tempfile
import unittest

from tests.support.paths import REPOSITORY
from tools import image_notices as notices
from tools.release_bundle import supplemental_files

DOCKER = REPOSITORY / "deploy" / "docker"


class ImageNotices(unittest.TestCase):
    def test_each_supplement_matches_both_image_locks_and_retained_text(self):
        folder = DOCKER / "notices"
        manifest = folder / "supplemental.json"
        items = json.loads(manifest.read_text())["notices"]
        self.assertEqual({i["distribution"] for i in items}, {"tokenizers", "flatbuffers"})
        records = json.loads((folder / "wheels.json").read_text())
        self.assertEqual(len(supplemental_files(manifest, records)), 2)
        for profile in ("hosted", "local"):
            lock = (DOCKER / f"requirements-{profile}.txt").read_text()
            for wheel in records:
                notices.check_wheel(wheel, lock, wheel["version"], wheel["payload_sha256"])
                for bad in ("", "0" * 64):
                    with self.assertRaises(ValueError):
                        notices.check_wheel(wheel, lock, wheel["version"], bad)
                with self.assertRaises(ValueError):
                    notices.check_wheel(wheel, lock.replace(wheel["sha256"], ""), wheel["version"],
                                        wheel["payload_sha256"])

    def test_nested_licences_and_vendor_files_survive(self):
        self.assertTrue(notices.is_notice("p.dist-info/licenses/fonts/foo.txt"))
        self.assertTrue(notices.is_notice("onnxruntime/ThirdPartyNotices.txt"))
        self.assertTrue(notices.is_notice("lib/COPYING"))
        self.assertFalse(notices.is_notice("lib/mod.py"))
        self.assertFalse(notices.is_notice("../LICENSE"))

    def test_debian_inventory_requires_each_copyright(self):
        with tempfile.TemporaryDirectory() as tmp:
            docs = Path(tmp)
            (docs / "demo").mkdir()
            with self.assertRaises(FileNotFoundError):
                notices.debian("demo:amd64\t2.0\n", docs)
            (docs / "demo" / "copyright").write_text("Retained")
            entry, = notices.debian("demo:amd64\t2.0\n", docs)
            self.assertEqual((entry["name"], entry["version"]), ("demo:amd64", "2.0"))
            self.assertEqual(len(entry["sha256"]), 64)

    def test_build_checks_the_installed_image_without_network(self):
        dockerfile = (DOCKER / "Dockerfile").read_text()
        self.assertIn("RUN --network=none /opt/ragdev/bin/python -B /source/tools/image_notices.py", dockerfile)
        self.assertIn("COPY --from=installed /opt/ragdev /opt/ragdev", dockerfile)
