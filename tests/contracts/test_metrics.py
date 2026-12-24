"""Operating figures: useful to the operator, never public, and without anyone's data."""
from dataclasses import replace
from functools import partial
import os
import socket
import threading
import time
import urllib.request
from unittest.mock import patch

from starlette.testclient import TestClient

from rag_developer_kit.access import HOST_ACCESS
from rag_developer_kit.errors import ProviderUnavailableError, RagDevError
from rag_developer_kit.metrics import FAILURES, Metrics
from rag_developer_kit.product_server import create_product_server
from rag_developer_kit.reader import ReaderService
from rag_developer_kit.shared_state import RateLimit
from tests.contracts.test_app_isolation import CALLERS, QUESTION, READ, WRITE, IsolationCase, principal
from tests.support.identity import FakeAuthority


class MetricsTests(IsolationCase):
    def setUp(self):
        super().setUp()
        authority = self.authority = FakeAuthority()
        authority.valid_tokens = dict(CALLERS)
        # A fixed clock, so that a test cannot straddle two minutes.
        with patch("rag_developer_kit.product_server.RateLimit", partial(RateLimit, clock=lambda: 1230.0)):
            _, self.asgi = create_product_server(replace(self.settings, caller_requests_per_minute=6), self.app,
                                                 authority=authority)
        self.client = TestClient(self.asgi, base_url=self.settings.public_base_url)
        self.client.__enter__()
        self.addCleanup(self.client.__exit__, None, None, None)

    def call(self, method, path, token="red-token", **options):
        return self.client.request(method, path, headers={"Authorization": f"Bearer {token}"}, **options)

    def value(self, name, **labels):
        return self.asgi.metrics.registry.get_sample_value(name, labels)

    def test_requests_answers_and_documents_are_counted(self):
        self.assertEqual(self.call("POST", "/v1/answer", json={"question": QUESTION}).status_code, 200)
        self.call("GET", f"/v1/documents/{self.documents['red']}")
        self.call("GET", "/v1/documents/missing")
        self.assertEqual(self.value("ragdev_answers_total", outcome="answer"), 1)
        self.assertEqual(self.value("ragdev_answer_seconds_count"), 1)
        self.assertEqual(sum(self.value("ragdev_sentences_total", support=item) or 0
                             for item in ("supported", "unsupported", "unchecked")), 1)
        for status, count in (("200", 1), ("404", 1)):
            self.assertEqual(self.value("ragdev_requests_total", route="/v1/documents/{id}", method="GET",
                                        status=status), count)
        self.assertEqual(self.value("ragdev_documents", status="ready"), 5)
        self.assertEqual(self.value("ragdev_documents", status="processing"), 0)

    def test_failures_and_refusals_are_counted(self):
        with patch.object(self.app.answers.provider, "answer", side_effect=ProviderUnavailableError("down")):
            for _ in range(8):
                self.call("POST", "/v1/answer", json={"question": QUESTION})
        self.assertEqual(self.value("ragdev_answers_total", outcome="error"), 6)
        self.assertEqual(self.value("ragdev_requests_total", route="/v1/answer", method="POST", status="429"), 2)

    def test_the_first_failure_of_each_kind_is_seen(self):
        def failed(kind):
            return self.value("ragdev_failed_requests_total", kind=kind)
        for kind in FAILURES:  # A chart sees only changes, so every kind must stand at zero from the start.
            self.assertEqual(failed(kind), 0, kind)
        self.call("GET", "/v1/documents/missing")
        self.call("GET", "/v1/documents", token="unknown")
        with patch.object(self.app.answers.provider, "answer", side_effect=ProviderUnavailableError("down")), \
                self.assertLogs("rag_developer_kit.reader", "WARNING") as logged:
            self.call("POST", "/v1/answer", json={"question": QUESTION})
        self.assertIn("provider_unavailable", logged.output[0])
        self.assertNotIn(QUESTION, logged.output[0])
        self.assertEqual([failed(kind) for kind in FAILURES], [1, 1, 0, 0, 1, 0])

    def test_a_request_the_browser_gave_up_is_no_failure(self):
        async def leave():
            sent, scope = [], {
                "type": "http", "http_version": "1.1", "method": "POST", "path": "/api/catalog", "raw_path": b"/api/catalog",
                "query_string": b"", "scheme": "https", "server": ("rag.example.test", 443), "client": ("127.0.0.1", 1), "root_path": "",
                "headers": [(b"host", b"rag.example.test"), (b"origin", self.settings.public_base_url.encode()),
                            (b"cookie", b"ragdev_access=web; ragdev_csrf=x"), (b"x-ragdev-csrf", b"x")]}

            async def receive():
                return {"type": "http.disconnect"}

            async def send(message):
                sent.append(message)
            try:
                await self.asgi(scope, receive, send)
            except Exception:
                pass
        self.authority.valid_tokens["web"] = principal("boss", "person", "admin", (READ, WRITE))
        self.client.portal.call(leave)
        self.assertEqual(self.value("ragdev_failed_requests_total", kind="failed here"), 0)

    def test_a_refused_file_and_a_cancelled_question_are_not_taken_for_bad_requests(self):
        def failed(kind):
            return self.value("ragdev_failed_requests_total", kind=kind)
        self.call("POST", "/v1/documents", files={"file": ("picture.png", b"png")})
        self.asgi.metrics.requested("/api/upload", "POST", 422)
        self.asgi.metrics.requested("/api/ask", "POST", 422)
        self.assertEqual((failed("file refused"), failed("not valid or not found")), (2, 1))

    def test_a_cancelled_question_is_no_error(self):
        cancelled = threading.Event()
        cancelled.set()
        reader = ReaderService(self.app, metrics=self.asgi.metrics)
        with self.assertRaises(RagDevError):
            reader.ask(QUESTION, access=HOST_ACCESS, cancel_event=cancelled)
        self.assertEqual((self.value("ragdev_answers_total", outcome="cancelled"),
                          self.value("ragdev_answers_total", outcome="error")), (1, 0))

    def test_the_worker_and_redis_are_watched(self):
        self.assertEqual(self.value("ragdev_part_works", part="worker"), 0)
        with self.app.showing_life():
            for _ in range(100):
                if self.app.worker_runs():
                    break
                time.sleep(0.05)
            self.assertEqual(self.value("ragdev_part_works", part="worker"), 1)
            sign = self.app.settings.data_dir / "worker-alive"
            os.utime(sign, (time.time() - 90,) * 2)  # It stopped without a word.
            self.assertEqual(self.value("ragdev_part_works", part="worker"), 0)
        self.assertFalse(sign.exists())
        self.assertIsNone(self.value("ragdev_part_works", part="redis"))  # Not configured here.

    def test_the_figures_hold_nobodys_data(self):
        self.call("POST", "/v1/answer", json={"question": QUESTION})
        self.call("GET", "/v1/documents/" + self.documents["red"])
        self.call("GET", "/secret-path")
        text = self.asgi.metrics.text()
        for private in ("zephyr", "ORCHID", "codes.txt", "collection-red", "app-red", "secret-path",
                        self.documents["red"], "example.test"):
            self.assertNotIn(private, text)

    def test_the_public_server_has_no_figures_page(self):
        for path in ("/metrics", "/v1/metrics"):
            for token in ("admin-token", "red-token"):
                response = self.call("GET", path, token)
                self.assertEqual(response.status_code, 404)
                self.assertNotIn("ragdev_", response.text)

    def test_the_figures_are_served_to_this_computer_only(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        stop = self.asgi.metrics.serve(port)
        self.addCleanup(stop)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics") as response:
            self.assertIn(b"ragdev_requests_total", response.read())
        others = {item[4][0] for item in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)} - {"127.0.0.1"}
        for address in others:
            with self.subTest(), socket.socket() as outside:
                outside.settimeout(1)
                self.assertNotEqual(outside.connect_ex((address, port)), 0)

    def test_a_failing_database_does_not_break_the_page(self):
        metrics = Metrics(library=object())
        self.assertIn("ragdev_answers_total", metrics.text())
