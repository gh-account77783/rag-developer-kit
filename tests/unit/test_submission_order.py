"""The newest upload of a file always wins, whatever fails, waits or is deleted on the way."""
from pathlib import Path
import random
import tempfile
import threading
import unittest
from unittest.mock import patch

from rag_developer_kit.embeddings import HashEmbedding
from rag_developer_kit.errors import DocumentBusyError, JobQueueFullError, RagDevError, SupersededError
from rag_developer_kit.parsing import ExtractedSegment, Extensions, ExtractionResult
from rag_developer_kit.providers import ExtractiveProvider
from rag_developer_kit.service import RagDevApplication
from rag_developer_kit.storage import MemoryGraphStore, MemoryVectorStore
from tests.support.application import make_settings


class Crash(BaseException):
    """The process ends here: nothing after it runs."""


class PlainText:
    """Reads text without starting a process for each upload."""

    def cleanup_abandoned(self):
        pass

    extensions = Extensions({}, {})

    def require(self, suffix):
        return suffix

    def extract(self, raw, suffix):
        return ExtractionResult("text/plain", "plain-v1", (ExtractedSegment(raw.decode(), "line 1"),))


class Reader:
    def __init__(self):
        self.read = []

    def facts(self, chunk, title):
        self.read.append(title)
        return []


class OrderCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.vectors = [MemoryVectorStore(HashEmbedding(64)) for _ in range(4)]
        self.graph, self.model = MemoryGraphStore(), Reader()

    def start(self, **options):
        settings = make_settings(self.root, retrieval_profile="hybrid", reranker_provider="none",
                                 embedding_dimension=64, **options)
        first, second, third, fourth = self.vectors
        app = RagDevApplication(settings, vector=first, hybrid_vector=second, fact_vector=third, name_vector=fourth,
                                graph=self.graph, provider=ExtractiveProvider(), facts_model=self.model, extractor=PlainText())
        self.addCleanup(app.close)
        app.metadata.set_reading_facts(False)
        return app

    def upload(self, app, text, name="note.txt"):
        return app.ingestion.prepare_upload(text.encode(), name, collection_id="default")

    @staticmethod
    def fail_here(point):
        if point == "before_publish":
            raise DocumentBusyError("made to fail")

    def drain(self, app):
        while True:
            try:
                if app.jobs.run_once() is None:
                    return
            except RagDevError:
                pass

    def live(self, app, name="note.txt"):
        """The text readers get for this file."""
        for document in app.metadata.list_documents():
            if document.display_name == name:
                return ("".join(chunk.text for chunk in app.metadata.all_chunks_for_version(document.active_version_id))
                        if document.active_version_id else None)
        return None

    def count(self, app, table, where="1=1", *values):
        with app.metadata.connection() as connection:
            return connection.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", values).fetchone()[0]


class NewestWinsTests(OrderCase):
    def test_going_back_to_an_earlier_text_waits_its_turn(self):
        app = self.start()
        self.upload(app, "one"), self.drain(app)
        self.upload(app, "two"), self.drain(app)
        self.upload(app, "three")
        self.upload(app, "one")
        self.drain(app)
        self.assertEqual(self.live(app), "one")

    def test_sending_a_waiting_file_again_moves_it_behind_what_came_after_it(self):
        app = self.start()
        self.upload(app, "one")
        self.upload(app, "two")
        self.upload(app, "one")
        self.drain(app)
        self.assertEqual(self.live(app), "one")

    def test_sending_the_file_being_read_again_drops_what_came_after_it(self):
        app = self.start()
        first = self.upload(app, "one")
        app.ingestion.failure_injector = lambda point: (
            self.upload(app, "two"), self.upload(app, "one")) if point == "before_publish" else None
        app.jobs.run_once()
        app.ingestion.failure_injector = None
        self.drain(app)
        self.assertEqual(self.live(app), "one")
        self.assertEqual(app.metadata.job(first.job.job_id).status.value, "succeeded")

    def test_a_later_upload_waits_for_one_a_crashed_worker_left_behind(self):
        app = self.start()
        old, new = self.upload(app, "old"), self.upload(app, "new")
        other = self.upload(app, "another file", "other.txt")
        with app.metadata.transaction() as connection:
            connection.execute("UPDATE jobs SET status='running', lease_owner='gone', lease_expires_at='2100' "
                               "WHERE job_id=?", (old.job.job_id,))
        self.drain(app)
        self.assertEqual(app.metadata.job(new.job.job_id).status.value, "queued")
        self.assertEqual(app.metadata.job(other.job.job_id).status.value, "succeeded")
        with app.metadata.transaction() as connection:
            connection.execute("UPDATE jobs SET lease_expires_at='2000' WHERE job_id=?", (old.job.job_id,))
        app.jobs.reconcile()
        self.drain(app)
        self.assertEqual(self.live(app), "new")

    def test_trying_an_old_failure_again_never_replaces_a_newer_version(self):
        app = self.start()
        app.ingestion.failure_injector = lambda point: self.fail_here(point)
        old = self.upload(app, "old")
        self.drain(app)
        app.ingestion.failure_injector = None
        self.upload(app, "new"), self.drain(app)
        app.metadata.retry_job(old.job.job_id)
        self.drain(app)
        self.assertEqual(self.live(app), "new")
        self.assertEqual(app.metadata.job(old.job.job_id).error_code, "superseded_by_upload")

    def test_any_order_of_uploads_deletions_and_crashes_ends_with_the_last_request(self):
        for seed in range(12):
            with self.subTest(seed=seed):
                self.setUp()
                app, choose, expected = self.start(), random.Random(seed), None

                def crash(point):
                    if choose.random() < 0.08:
                        raise Crash

                for step in range(14):
                    action = choose.choice(("upload", "upload", "again", "delete", "work"))
                    try:
                        if action in {"upload", "again"}:
                            text = choose.choice(("red", "green", "blue")) if action == "again" else f"text {step}"
                            self.upload(app, text)
                            expected = text
                        elif action == "delete" and app.metadata.list_documents():
                            app.ingestion.prepare_delete(app.metadata.list_documents()[0].document_id)
                            expected = None
                        else:
                            app.ingestion.failure_injector = crash
                            app.jobs.run_once()
                    except (Crash, RagDevError):
                        pass
                    app.ingestion.failure_injector = None
                    with app.metadata.transaction() as connection:
                        connection.execute("UPDATE jobs SET lease_expires_at='2000' WHERE status='running'")
                    app.jobs.reconcile()
                self.drain(app)
                self.assertEqual(self.live(app), expected)
                self.assertTrue(app.audit_manifest().available)
                if expected is None:
                    self.assertEqual(self.count(app, "chunks"), 0)


class SavedTogetherTests(OrderCase):
    def test_a_full_queue_leaves_nothing_behind(self):
        app = self.start(max_queued_jobs=1)
        self.upload(app, "first", "first.txt")
        with self.assertRaises(JobQueueFullError):
            self.upload(app, "second", "second.txt")
        self.assertEqual([item.display_name for item in app.metadata.list_documents()], ["first.txt"])
        self.assertEqual((self.count(app, "versions"), self.count(app, "engine_indexes"), self.count(app, "chunks")),
                         (1, 1, 1))
        self.assertEqual(len([path for path in app.settings.files_dir.rglob("original*") if path.is_file()]), 1)

    def test_a_crash_while_saving_leaves_no_document_that_never_finishes(self):
        app = self.start()

        def crash(point):
            if point == "after_metadata":
                raise Crash

        app.ingestion.failure_injector = crash
        with self.assertRaises(Crash):
            self.upload(app, "one")
        self.assertEqual(self.count(app, "documents"), self.count(app, "jobs"))

    def test_a_file_deleted_while_its_replacement_was_prepared_leaves_no_text(self):
        app = self.start()
        seed = self.upload(app, "before")
        self.drain(app)

        def delete(point):
            if point == "after_stage":
                app.ingestion.failure_injector = None
                app.ingestion.prepare_delete(seed.document.document_id)
                self.drain(app)

        app.ingestion.failure_injector = delete
        with self.assertRaises(DocumentBusyError):
            self.upload(app, "after")
        self.assertEqual(self.count(app, "chunks"), 0)
        self.assertEqual([path for path in app.settings.files_dir.rglob("original*") if path.is_file()], [])


class AfterPublicationTests(OrderCase):
    def test_a_problem_after_publication_does_not_call_a_live_version_failed(self):
        app = self.start()

        def fail(point):
            if point == "after_publish":
                raise DocumentBusyError("made to fail")

        app.ingestion.failure_injector = fail
        sent = self.upload(app, "one")
        app.jobs.run_once()
        self.assertEqual(self.live(app), "one")
        self.assertEqual(app.metadata.job(sent.job.job_id).status.value, "succeeded")

    def test_facts_of_a_replaced_version_are_removed_later_when_a_store_was_down(self):
        self.model.facts = lambda chunk, title: [("Ravi", "knows", "Asha")]
        app = self.start()
        app.metadata.set_reading_facts(True)
        first = self.upload(app, "Ravi knows Asha.")
        self.drain(app)
        self.assertEqual(self.count(app, "facts"), 1)
        working = app.facts.graph.remove_facts

        def down(*args):
            raise DocumentBusyError("made to fail")

        app.facts.graph.remove_facts = down
        app.metadata.set_reading_facts(False)
        second = self.upload(app, "Nothing here.")
        app.jobs.run_once()
        self.assertEqual(app.metadata.job(second.job.job_id).status.value, "succeeded")
        app.facts.graph.remove_facts = working
        with app.metadata.transaction() as connection:
            connection.execute("UPDATE jobs SET available_at='2000' WHERE status='queued'")
        self.drain(app)
        self.assertEqual(self.count(app, "facts", "version_id=?", first.version.version_id), 0)
        self.assertTrue(app.audit_manifest().available)

    def test_going_back_to_a_version_repairs_what_its_index_lost(self):
        app = self.start()
        first = self.upload(app, "one")
        self.drain(app)
        index = app.indexes.ready(first.document.document_id, "graph").index_id
        self.upload(app, "two"), self.drain(app)
        with app.metadata.transaction() as connection:
            connection.execute("DELETE FROM graphmind_lexical WHERE index_id=?", (index,))
        self.vectors[1].delete_items(app.installation_id, list(
            self.vectors[1].chunk_ids_for_version(app.installation_id, index)))
        self.upload(app, "one"), self.drain(app)
        self.assertEqual(self.live(app), "one")
        self.assertTrue(app.audit_manifest().available)


class UpgradeTests(OrderCase):
    def test_a_library_from_0_2_1_keeps_its_order_and_its_keyword_search(self):
        app = self.start()
        app.ingestion.failure_injector = self.fail_here
        failed = self.upload(app, "an earlier text")
        self.drain(app)
        app.ingestion.failure_injector = None
        first = self.upload(app, "harbour lights")
        self.drain(app)
        waiting = [self.upload(app, "second text"), self.upload(app, "third text")]
        before = [job.job_id for job in app.metadata.list_jobs()]
        with app.metadata.transaction() as connection:  # As 0.2.1 left it.
            for statement in ("DROP TABLE lexical_units", "DROP INDEX idx_jobs_document",
                              "DROP INDEX idx_fact_passages_status", "ALTER TABLE jobs DROP COLUMN sequence",
                              "ALTER TABLE documents DROP COLUMN published_sequence", "PRAGMA user_version = 7"):
                connection.execute(statement)
        app.close()
        app = self.start()
        self.assertEqual([job.job_id for job in app.metadata.list_jobs()], before)
        index = app.indexes.ready(first.document.document_id, "graph").index_id
        self.assertEqual(len(app.hybrid.lexical.search("harbour", index_ids={index})), 1)
        app.metadata.retry_job(failed.job.job_id)  # It failed before the upgrade, and is still the older one.
        with self.assertRaises(SupersededError):
            app.jobs.run_once()
        self.assertTrue(app.audit_manifest().available)
        self.drain(app)
        self.assertEqual(self.live(app), "third text")
        self.assertEqual(app.metadata.job(waiting[0].job.job_id).status.value, "succeeded")


class PausedReadingTests(OrderCase):
    def test_no_file_reaches_the_fact_model_while_reading_is_off(self):
        app = self.start()
        app.metadata.set_reading_facts(True)
        self.upload(app, "one", "one.txt")
        app.jobs.run_once()  # Its facts now wait to be read.
        app.metadata.set_reading_facts(False)
        self.upload(app, "two", "two.txt")
        self.drain(app)
        self.assertEqual(self.model.read, [])
        app.metadata.set_reading_facts(True)
        app.facts.request_missing()
        self.drain(app)
        self.assertEqual(sorted(self.model.read), ["one.txt", "two.txt"])

    def test_an_upload_goes_before_facts_and_does_not_wait_for_a_slow_model(self):
        app = self.start()
        app.metadata.set_reading_facts(True)
        first = self.upload(app, "one", "one.txt").document.document_id
        app.jobs.run_once()  # Its facts now wait to be read.
        asked, let_go = threading.Event(), threading.Event()
        self.addCleanup(let_go.set)

        def slow(chunk, title):
            if not asked.is_set():
                asked.set()
                let_go.wait(30)
            self.model.read.append(title)
            return []
        with patch.object(self.model, "facts", side_effect=slow), patch("rag_developer_kit.rag.graph.facts.LOOK_FOR_UPLOADS", .02):
            step = threading.Thread(target=app.jobs.run_once)
            step.start()
            self.assertTrue(asked.wait(10))
            self.upload(app, "two", "two.txt")
            step.join(10)
            self.assertFalse(step.is_alive())
            self.assertEqual(app.jobs.run_once().operation, "import_document")
            self.assertEqual(self.live(app, "two.txt"), "two")
            self.assertEqual(self.count(app, "fact_passages", "document_id=? AND status='pending'", first), 1)
            self.drain(app)
        self.assertEqual(self.count(app, "fact_passages", "status='done'"), 2)


if __name__ == "__main__":
    unittest.main()
