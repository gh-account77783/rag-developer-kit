"""Reader selection shares admission and source eligibility across engines."""
from pathlib import Path
import tempfile
import unittest

from rag_developer_kit.access import HOST_ACCESS
from rag_developer_kit.reader import ReaderService
from rag_developer_kit.rag.components.contracts import QueryContext
from tests.unit.test_ingestion_lifecycle import make_app, run_submission


class EngineRoutingTests(unittest.TestCase):
    def test_reader_document_scope_and_unconfigured_engine_fail_without_fallback(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            a, b = root / "a.txt", root / "b.txt"
            a.write_text("Cerulean is the deployment color.", encoding="utf-8")
            b.write_text("Amber is another deployment color.", encoding="utf-8")
            with make_app(root) as app:
                first, second = run_submission(app, a), run_submission(app, b)
                reader = ReaderService(app)
                result = reader.search_documents("deployment color", access=HOST_ACCESS, document_ids=[first.document.document_id])
                self.assertTrue(result["results"])
                self.assertEqual({item["document_id"] for item in result["results"]}, {first.document.document_id})
                with self.assertRaises(ValueError):  # RAG Developer Kit is the one engine in this release.
                    reader.search_documents("deployment color", access=HOST_ACCESS, engine_id="another",
                                            document_ids=[second.document.document_id])
                app.ingestion.prepare_delete(first.document.document_id)
                from rag_developer_kit.errors import DocumentNotFoundError
                with self.assertRaises(DocumentNotFoundError):
                    reader.search_documents("deployment color", access=HOST_ACCESS, document_ids=[first.document.document_id])

    def test_context_rejects_invalid_selection_and_keeps_unique_opaque_identifiers(self):
        self.assertEqual(QueryContext("graph", ["doc-1", "doc-1"]).document_ids, ("doc-1",))
        for engine, documents in (({}, ()), ("unknown", ()), ("graph", "doc-1"),
                                  ("graph", ["../outside"])):
            with self.subTest(engine=engine), self.assertRaises(ValueError):
                QueryContext(engine, documents)
