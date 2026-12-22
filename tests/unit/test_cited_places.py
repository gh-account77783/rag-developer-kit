"""What an answer rests on: exact words, their line, and the source opened there."""
from rag_developer_kit.access import Access
from rag_developer_kit.errors import DocumentNotFoundError
from rag_developer_kit.rag.components.quoting import line_of, quote
from rag_developer_kit.reader import ReaderService
from tests.support.application import make_app
from tests.unit.test_submission_order import OrderCase

EVERYTHING = Access(None, None)
LONG = "\n".join(f"Rule {number}: berth {number} is closed." for number in range(1, 60)) + "\nThe lamp of the gate is green."


class CitedPlaceTests(OrderCase):
    def opened(self, app):
        self.upload(app, LONG, "rules.txt"), self.drain(app)
        reader = ReaderService(app)
        answer = reader.ask("What colour is the lamp of the gate?", access=EVERYTHING)
        source = answer["citations"][0]
        return reader, answer, reader.fetch_document(source["document_id"], access=EVERYTHING, max_chars=400,
                                                     passage=source["citation_id"])

    def test_a_source_opens_at_the_cited_place_and_the_quote_names_its_line(self):
        reader, answer, shown = self.opened(self.start(chunk_size=180, chunk_overlap=20))
        self.assertIn("The lamp of the gate is green.", shown["text"])
        self.assertTrue(shown["starts_later"])
        quoted = answer["sentences"][0]["quotes"][0]
        self.assertEqual((quoted["text"], quoted["line"]), ("The lamp of the gate is green.", 60))
        self.assertTrue(set(answer["citations"][0]["found_by"]) <= {"words", "meaning"})
        with self.assertRaises(DocumentNotFoundError):
            reader.fetch_document(answer["citations"][0]["document_id"], access=EVERYTHING, passage="other")

    def test_the_legacy_search_opens_the_source_at_its_start(self):
        app = make_app(self.root)
        self.addCleanup(app.close)
        self.upload(app, LONG, "rules.txt"), self.drain(app)
        reader = ReaderService(app)
        found = reader.search_documents("Which lamp is green?", access=EVERYTHING)["results"][0]
        shown = reader.fetch_document(found["document_id"], access=EVERYTHING, max_chars=400, passage=found["citation_id"])
        self.assertTrue(shown["text"].startswith("[lines 1-"))
        self.assertNotIn("starts_later", shown)

    def test_a_quote_is_one_piece_that_clearly_matches(self):
        passage = "Fees\nA berth costs 40 euros a night. Children under 12 stay for free, and dogs must be on a lead at all times " \
                  "while they are on the pier, in the office or near the boats.\nThe office opens at 9."
        self.assertEqual(quote("Dogs need a lead on the pier.", passage)[:12], "Children und")
        self.assertEqual(quote("The office opens at 9.", passage), "The office opens at 9.")
        self.assertEqual(quote("Whales are mammals.", passage), "")
        self.assertIsNone(line_of("same", "same\nsame"))


del OrderCase  # Its own tests run in their module.
