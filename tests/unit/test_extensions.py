"""Own file readers and splitters, installed as packages in a folder and loaded only by the parser process."""
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

from rag_developer_kit import cli
from rag_developer_kit.errors import ConfigurationError, DocumentParseError, ExtensionError, UnsupportedFileError
from rag_developer_kit.parsing import IsolatedExtractor
from tests.support.application import make_app

EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "html_reader"
PAGE = b"""<html><head><title>T</title><script>steal()</script></head><body><p>Read this first.</p>
<h2>Opening <i>hours</i></h2><p>The harbour gate opens at 06:30.</p><table><tr><td>Friday</td><td>07:15</td></tr></table>
<h2>Closing</h2><p>It closes at 22:00.</p></body></html>"""


class ExtensionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / "extensions"
        self.folder.mkdir()
        self.app = make_app(self.root / "data")
        self.addCleanup(self.app.close)

    def package(self, code="", readers="", splitters=""):
        """What `pip install --target` leaves in the folder."""
        shutil.copy(EXAMPLE / "ragdev_html_reader.py", self.folder)
        (self.folder / "own.py").write_text("from rag_developer_kit.extend import *\n" + code, encoding="utf-8")
        info = self.folder / "own-1.0.dist-info"
        info.mkdir(exist_ok=True)
        (info / "METADATA").write_text("Metadata-Version: 2.1\nName: own\nVersion: 1.0\n", encoding="utf-8")
        (info / "entry_points.txt").write_text(
            f"[rag_developer_kit.readers]\nhtml = ragdev_html_reader:HtmlReader\n{readers}\n"
            f"[rag_developer_kit.splitters]\n{splitters}\n", encoding="utf-8")

    def extractor(self, **changes):
        return IsolatedExtractor(replace(self.app.settings, extensions_dir=self.folder, **changes))

    def test_the_example_reader_gives_text_and_places(self):
        self.package()
        extractor = self.extractor(file_readers=("html",))
        found = extractor.extract(PAGE, ".HTML")
        self.assertEqual([(item.locator, item.text) for item in found.segments], [
            ("start of the page", "Read this first."),
            ('section "Opening hours"', "Opening hours\nThe harbour gate opens at 06:30.\nFriday 07:15"),
            ('section "Closing"', "Closing\nIt closes at 22:00.")])
        self.assertEqual((found.media_type, found.extractor_fingerprint), ("text/html", "reader:html:1"))
        self.assertIn(".htm", extractor.media_types)
        self.assertNotIn("ragdev_html_reader", sys.modules)  # The server itself never loads it.
        with self.assertRaisesRegex(UnsupportedFileError, "CSV, .htm, .html$"):
            extractor.extract(b"a", ".exe")
        with self.assertRaisesRegex(DocumentParseError, "not UTF-8"):
            extractor.extract(b"\xff\xfe\x00", ".html")

    def test_an_own_format_can_be_uploaded_and_published(self):
        self.package()
        self.app.extractor = self.app.ingestion.extractor = self.extractor(file_readers=("html",))
        collection = self.app.settings.collection_id
        submission = self.app.ingestion.prepare_upload(PAGE, "hours.html", collection_id=collection)
        self.app.jobs.run_job(submission.job.job_id)
        document = self.app.metadata.document(submission.document.document_id)
        self.assertEqual((document.active_version_id, document.media_type), (submission.version.version_id, "text/html"))
        self.assertEqual([item.locator for item in self.app.metadata.all_chunks_for_version(document.active_version_id)],
                         ["start of the page", 'section "Opening hours"', 'section "Closing"'])

    def test_a_splitter_decides_where_passages_start_and_end(self):
        self.package("""
class Lines:
    version = "3"
    def split(self, text, size, overlap):
        at = 0
        for line in text.splitlines(True):
            yield at, at + len(line)
            at += len(line)
""", splitters="lines = own:Lines")
        self.app.ingestion.extractor = self.extractor(text_splitter="lines")
        for name, places in (("a.txt", ["line 1", "line 2"]), ("a.md", ["lines 1-2, part 1", "lines 1-2, part 2"])):
            version = self.app.ingestion.prepare_upload(b"First rule.\nSecond rule.", name,
                                                        collection_id=self.app.settings.collection_id).version
            chunks = self.app.metadata.all_chunks_for_version(version.version_id)
            self.assertEqual([(item.text.strip(), item.locator) for item in chunks],
                             list(zip(["First rule.", "Second rule."], places)))
            self.assertTrue(version.chunker_fingerprint.startswith("splitter:lines:3:"))

    def test_passages_outside_the_text_or_out_of_order_are_refused(self):
        for spans in ([(0, 99)], [(3, 5), (0, 2)], [(2, 2)]):
            self.package(f"class Bad:\n    version = '1'\n    def split(self, *_): return {spans}", splitters="bad = own:Bad")
            with self.subTest(spans=spans), self.assertRaisesRegex(ExtensionError, "out of order or outside"):
                self.extractor(text_splitter="bad").extract(b"Some words.", ".txt")

    def test_mistakes_are_named_and_printing_does_no_harm(self):
        self.package("""
import os
class Loud:
    suffixes, media_type, version = (".loud",), "text/plain", "1"
    def read(self, path):
        print("hello")
        os.write(1, b"hello")
        yield Section(path.read_text(), "all")
class Broken(Loud):
    suffixes = (".broken",)
    def read(self, path): raise KeyError("title")
class Nameless(Loud):
    suffixes = ()
""", readers="loud = own:Loud\nbroken = own:Broken\nnameless = own:Nameless\ntwin = own:Loud")
        self.assertEqual(self.extractor(file_readers=("loud",)).extract(b"text", ".loud").segments[0].text, "text")
        with self.assertRaisesRegex(ExtensionError, "\"broken\" failed: KeyError: 'title'"), \
                self.assertLogs("rag_developer_kit.parsing", "ERROR") as logged:
            self.extractor(file_readers=("broken",)).extract(b"text", ".broken")
        self.assertRegex(logged.output[0], r"own\.py\", line \d+, in read")  # Where the fault is, for its author.
        for names, message in ((("missing",), 'No installed packages offer the file reader "missing"'),
                               (("nameless",), "needs suffixes"), (("loud", "twin"), "both read .loud files")):
            with self.subTest(names=names), self.assertRaisesRegex(ConfigurationError, message):
                self.extractor(file_readers=names).media_types


    def test_one_file_can_be_read_to_try_a_reader_without_adding_it(self):
        self.package("""
class Broken:
    suffixes, media_type, version = (".broken",), "text/plain", "1"
    def read(self, path):
        print("got here")
        raise KeyError("title")
""", readers="broken = own:Broken")
        page, broken = self.root / "hours.html", self.root / "a.broken"
        page.write_bytes(PAGE), broken.write_bytes(b"text")

        def command(*arguments):
            output, said = io.StringIO(), io.StringIO()
            with patch.dict("os.environ", {"RAGDEV_EXTENSIONS_DIR": str(self.folder)}), \
                    redirect_stdout(output), redirect_stderr(said):
                try:
                    cli.main(["--data-dir", str(self.root / "other"), "read", *map(str, arguments)])
                    code = 0
                except SystemExit as exc:
                    code = exc.code
            return code, output.getvalue(), said.getvalue()

        code, output, _ = command("--reader", "html", page)
        self.assertEqual(code, 0)
        self.assertIn('[section "Closing"]\nClosing\nIt closes at 22:00.', output)
        self.assertIn("3 sections", output)
        code, _, said = command("--reader", "broken", broken)
        self.assertEqual(code, 2)
        self.assertRegex(said, r"in read\n(?s:.*)KeyError: 'title'")
        code, _, said = command(page)
        self.assertEqual((code, json.loads(said)["error"]), (2, "unsupported_file"))
        self.assertFalse((self.root / "other" / "metadata.sqlite3").exists())


if __name__ == "__main__":
    unittest.main()
