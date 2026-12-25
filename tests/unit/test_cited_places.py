"""What an answer rests on: exact words, their line, and the source opened there."""
from rag_developer_kit.access import Access
from rag_developer_kit.errors import DocumentNotFoundError
from rag_developer_kit.rag.components.quoting import line_of, quotes
from rag_developer_kit.reader import ReaderService
from tests.support.application import make_app
from tests.unit.test_submission_order import OrderCase

EVERYTHING = Access(None, None)


def quote(sentence, passage):
    return " + ".join(quotes(sentence, passage))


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

    def test_a_sentence_wrapped_over_lines_is_quoted_whole(self):
        passage = ("HARBOUR RULES\nMembers who cancel at least fourteen days before arrival receive a full\n"
                   "refund, and those who cancel later pay half of the fee for every night\nbooked. The office opens at 9.\n"
                   "Dogs\nLead needed")
        self.assertEqual(quote("Members who cancel later pay half of the fee.", passage),
                         "Members who cancel at least fourteen days before arrival receive a full refund, and those who "
                         "cancel later pay half of the fee for every night booked.")
        text = "First.\n" + passage
        self.assertEqual(line_of(quote("Cancel later and pay half of the fee.", passage), text), 3)

    def test_a_table_is_quoted_by_the_row_and_never_by_a_single_cell(self):
        table = "Plan | Reply time | Price\nGold | 4 hours | 900 euros\nSilver | 8 hours | 400 euros"
        self.assertEqual(quote("The Gold plan costs 900 euros.", table), "Gold | 4 hours | 900 euros")
        cells = "Plan\nReply time\nPrice\nGold\n4 hours\n900 euros\nSilver\n8 hours\n400 euros"
        self.assertEqual(quote("The Gold plan costs 900 euros.", cells), "")

    def test_the_names_of_the_columns_are_never_the_proof_when_a_row_is(self):
        table = ("Night watch\n\nStation | Call sign | Relief at | Equipment\nHarbour | Heron | 22:10 | Radio\n"
                 "Quarry | Lark |  | Lantern\nOrchard | Gold Finch | 23:40 | Thermal blanket")
        for sentence in ("No time is shown for the relief at Quarry station.",
                         "No time is shown for the relief at Quarry station; its relief-at cell is blank.",
                         "The Quarry row lists Lark as the call sign and Lantern as equipment, but the Relief at cell is blank."):
            self.assertEqual(quote(sentence, table), "Quarry | Lark | | Lantern", sentence)
        self.assertEqual(quote("The table gives the station, call sign and equipment.", table), "Station | Call sign | Relief at | Equipment")
        plain = "Monday | 09:00 | 17:00\nTuesday | 10:00 | 18:00"  # Its first row is no heading.
        self.assertEqual(quote("On Monday it is open from 09:00 to 17:00.", plain), "Monday | 09:00 | 17:00")
        fares = ("Route | Destination | Adult | Child | Notes\nKite | North Pier | 27 | 11 | Bikes need a blue tag\n"
                 "Tern | Coral Bay | 39 |  | Bring proof of age\nOsprey | Sable Point | 44 | 18 | Last boat at dusk\n\n"
                 "An empty field means no value has been supplied.")
        note = "An empty field means no value has been supplied."
        self.assertEqual(quotes("No child fare is listed for Tern to Coral Bay; the child field is empty, and the fare table "
                                "states an empty field means no value has been supplied.", fares), ["Tern | Coral Bay | 39 | | Bring proof of age", note])
        for sentence in ("An empty field means no value has been supplied.",  # Names no row, one by chance, or two alike.
                         "An empty field means no value has been supplied, not even for the last one.",
                         "For Tern and Osprey an empty field means no value has been supplied."):
            self.assertEqual(quotes(sentence, fares), [note], sentence)
        named = "Route: Juniper | Time: 09:45\nRoute: Cedar | Time: 10:15"
        self.assertEqual(quote("The Juniper route has the time 09:45.", named), "Route: Juniper | Time: 09:45")

    def test_nothing_is_quoted_that_a_passage_or_page_cuts_off(self):
        start = "nights in advance, a deposit of 50 euros is due.\nThe office opens at 9."
        self.assertEqual(quote("A deposit of 50 euros is due.", start), "")
        end = "The office opens at 9. A deposit of 50 euros is due from every guest who books more than seven\nnights in"
        self.assertEqual(quote("A deposit of 50 euros is due.", end), "")


    def test_the_numbers_of_a_sentence_must_be_in_its_quote(self):
        # As a PDF gives a table: a price stands in a cell of its own, and other sentences share more words.
        passage = ("Bike\nFull day\nDeposit\nCargo bike\n55 EUR\n350 EUR\nDiscounts\nGroups of eight or more people receive "
                   "fifteen percent off the full-day price when they\nbook at least three working days before the first day of "
                   "the rental. A cargo bike is 260 cm long.")
        self.assertEqual(quote("A cargo bike costs 55 EUR for a full day, with a deposit of 350 EUR.", passage), "")
        self.assertEqual(quote("The full-day price is lower for groups of eight.", passage)[:15], "Groups of eight")
        row = "Bike | Full day | Deposit\nCargo bike | 55 EUR | 350 EUR\nTandem | 49 EUR | 250 EUR"
        self.assertEqual(quote("A cargo bike costs 55 EUR for a full day, with a deposit of 350 EUR.", row), "Cargo bike | 55 EUR | 350 EUR")
        apart = "The gate opens at 06:30 every day. The lamp is green. The gate closes at 22:15 in winter."
        self.assertEqual(quote("The gate opens at 06:30 and closes at 22:15.", apart + "\nEnd of the rules for the gate."), apart)
        apart = "The gate opens at 06:30 every day.\nThe lamp is green.\nThe gate closes at 22:15 in winter."
        self.assertEqual(quote("The gate opens at 06:30 and closes at 22:15.", apart),
                         "The gate opens at 06:30 every day. + The gate closes at 22:15 in winter.")
        # A number that only another source holds asks nothing of this one.
        self.assertEqual(quote("The gate opens at 06:30, and a berth costs 40.", apart), "The gate opens at 06:30 every day.")


del OrderCase  # Its own tests run in their module.
