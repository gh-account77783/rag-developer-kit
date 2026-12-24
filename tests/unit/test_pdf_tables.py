"""Tables of a PDF keep their rows and columns, and everything else stays as it was."""
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from rag_developer_kit.config import Settings
from rag_developer_kit.ingestion import deterministic_segment_chunks
from rag_developer_kit.parsing import IsolatedExtractor
from rag_developer_kit.rag.components.quoting import quotes
from tests.support.pdf_documents import at, box, drawn

TIMES = [("Route", "Departure", "Bicycle slots", "Fare"), ("Willow", "07:10", "3", "12"), ("Juniper", "09:45", "6", "18"),
         ("Cedar", "", "2", "25")]
BEFORE = at(50, 740, "Saturday departures from Alder Quay.")
AFTER = at(50, 560, "The Juniper shuttle is operated by the Lantern Team.")


def table(rows, top, *, ruled, x=50, width=120, height=24):
    return [item for number, row in enumerate(rows) for column, cell in enumerate(row) for item in (
        *([box(x + column * width, top - 7 - number * height, width, height)] if ruled else []),
        *([at(x + 6 + column * width, top - number * height, cell)] if cell else []))]


class PdfTableTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.extractor = IsolatedExtractor(Settings(data_dir=Path(temporary.name), allowed_import_roots=()))

    def read(self, *pages):
        return self.extractor.extract(drawn(pages), ".pdf")

    def text(self, *commands):
        return self.read(commands).segments[0].text

    def test_each_row_stays_together_and_an_empty_cell_keeps_its_place(self):
        for ruled in (True, False):
            with self.subTest(ruled=ruled):
                text = self.text(BEFORE, *table(TIMES, 700, ruled=ruled), AFTER)
                self.assertEqual(text.splitlines(), [
                    "Saturday departures from Alder Quay.", "", "Route | Departure | Bicycle slots | Fare",
                    "Willow | 07:10 | 3 | 12", "Juniper | 09:45 | 6 | 18", "Cedar |  | 2 | 25", "",
                    "The Juniper shuttle is operated by the Lantern Team."])

    def test_cells_drawn_one_column_after_the_other_still_make_rows(self):
        cells = sorted(table(TIMES, 700, ruled=True), key=lambda item: (item.split()[4 if item.startswith("BT") else 0].zfill(4)))
        self.assertIn("Juniper | 09:45 | 6 | 18", self.text(BEFORE, *cells, AFTER))

    def test_a_cell_of_several_lines_is_one_cell(self):
        for ruled in (True, False):
            with self.subTest(ruled=ruled):
                rows = [item for number, (who, first, second, phone) in enumerate((
                    ("Role", "Duty", "", "Contact"), ("Warden", "Opens the gate and", "checks the lights", "114"),
                    ("Porter", "Carries luggage from", "the hall to the pier", "220"))) for item in (
                        *([box(50, 690 - number * 40, 90, 40), box(140, 690 - number * 40, 170, 40), box(310, 690 - number * 40, 90, 40)]
                          if ruled else []),
                        at(56, 718 - number * 40, who), at(146, 718 - number * 40, first),
                        *([at(146, 705 - number * 40, second)] if second else []), at(316, 718 - number * 40, phone))]
                text = self.text(*rows)
                self.assertIn("Warden | Opens the gate and checks the lights | 114", text)
                self.assertIn("Porter | Carries luggage from the hall to the pier | 220", text)

    def test_lists_and_newspaper_columns_are_no_tables(self):
        prose = ("The office opens every day at six and", "closes after the last boat has left.", "Visitors may wait in the hall, which",
                 "is heated in winter and has a clock.")
        columns = [at(x, 700 - 14 * number, line) for x in (50, 320) for number, line in enumerate(prose)]
        points = [item for number in range(4) for item in (at(50, 500 - 14 * number, "-"), at(80, 500 - 14 * number, f"Point {number}"))]
        self.assertNotIn("|", self.text(*columns, *points))

    def test_every_passage_of_a_long_table_names_its_columns_and_its_page(self):
        rows = [("Item", "Price", "Stock"), *((f"Lamp number {number}", f"{number}.50", str(number * 7)) for number in range(1, 29))]
        self.extractor.settings = replace(self.extractor.settings, chunk_size=300, chunk_overlap=30)
        found = self.read([at(50, 740, "First page.")], table(rows, 740, ruled=True, width=170, height=22))
        chunks = deterministic_segment_chunks(found, document_id="d", version_id="v", chunk_size=300, overlap=30)
        self.assertEqual(chunks[0].locator, "page 1")
        self.assertGreater(len(chunks), 3)
        for number, chunk in enumerate(chunks[1:], start=1):
            self.assertEqual(chunk.locator, f"page 2, part {number}")
            self.assertTrue(chunk.text.startswith("Item | Price | Stock\n"), chunk.text)
        text = "\n".join(item.text for item in chunks)
        for number in range(1, 29):
            self.assertEqual(text.count(f"Lamp number {number} | {number}.50 | {number * 7}\n") +
                             text.endswith(f"Lamp number {number} | {number}.50 | {number * 7}"), 1)

    def test_the_words_an_answer_rests_on_are_its_row(self):
        text = self.text(BEFORE, *table(TIMES, 700, ruled=True), AFTER)
        self.assertEqual(quotes("The Juniper shuttle leaves at 09:45, has 6 bicycle slots and costs 18.", text), ["Juniper | 09:45 | 6 | 18"])

    def test_tables_never_cost_the_text_its_time(self):
        self.extractor.settings = replace(self.extractor.settings, parser_timeout_seconds=30)
        original = self.extractor._ask
        self.extractor._ask = lambda request: original({**request, "limits": {**request["limits"], "seconds": 0}})
        found = self.read(table(TIMES, 700, ruled=True))
        self.assertIn("Juniper", found.segments[0].text)
        self.assertNotIn("|", found.segments[0].text)
        self.assertIn("pdf_tables_not_read_to_the_end", found.warnings)


if __name__ == "__main__":
    unittest.main()
