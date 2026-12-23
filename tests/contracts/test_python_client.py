"""The Python client against the real API, so a change to either one shows up here."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx

from rag_developer_kit.errors import ProviderAuthenticationError
from rag_developer_kit.reader import ReaderService
from tests.contracts.test_api import ApiCase

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "clients" / "python"))
from rag_developer_kit_client import RagDev, RagDevError  # noqa: E402

TOKEN_URL = "http://localhost/token"


class ClientCase(ApiCase):
    """Sends the client's requests to the real server application, in this process."""

    def setUp(self):
        super().setUp()
        self.tokens, self.seen, self.intercept = ["new-token"], [], None
        patcher = patch("rag_developer_kit_client.time.sleep")
        self.slept = patcher.start()
        self.addCleanup(patcher.stop)
        self.rag = RagDev("http://localhost", "app-new", "fixture-app-secret", TOKEN_URL,
                             transport=httpx.MockTransport(self.serve))
        self.addCleanup(self.rag.close)

    def serve(self, request):
        path = request.url.path
        self.seen.append((request.method, path))
        if path == "/token":
            if not self.tokens:
                return httpx.Response(401, json={"error": "invalid_client"})
            return httpx.Response(200, json={"access_token": self.tokens.pop(0), "expires_in": 300})
        if self.intercept is not None and (reply := self.intercept(request)) is not None:
            return reply
        if path.startswith("/v1/jobs/"):
            self.app.jobs.run_job(path.rsplit("/", 1)[1])
        reply = self.client.request(request.method, request.url.raw_path.decode(), content=request.read(),
                                    headers={key: value for key, value in request.headers.items() if key != "host"})
        return httpx.Response(reply.status_code, content=reply.content,
                              headers={key: value for key, value in reply.headers.items() if key == "retry-after"})


class UseTests(ClientCase):
    def test_upload_ask_replace_and_delete(self):
        document = self.rag.upload(b"The harbour gate opens at 06:30 every day.", "guide.txt")
        self.assertEqual((document.name, document.status), ("guide.txt", "ready"))
        answer = self.rag.ask("When does the harbour gate open?")
        self.assertTrue(answer.found)
        self.assertIn("06:30", answer.text)
        source = answer.sentences[0].sources[0]
        self.assertEqual((source.document_id, source.version_id, source.document),
                         (document.id, document.version_id, "guide.txt"))
        self.assertEqual(answer.fully_supported, all(item.support == "supported" for item in answer.sentences))
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "guide.txt"
            path.write_text("The harbour gate opens at 07:15 every day.", encoding="utf-8")
            again = self.rag.upload(path)
        self.assertEqual(again.id, document.id)
        self.assertNotEqual(again.version_id, document.version_id)
        self.assertEqual([item.id for item in self.rag.documents()], [document.id])
        self.rag.delete(document.id)
        self.assertEqual(self.rag.documents(), [])
        with self.assertRaises(RagDevError) as caught:
            self.rag.document(document.id)
        self.assertEqual((caught.exception.status, caught.exception.code), (404, "document_not_found"))

    def test_a_question_can_be_limited_to_one_collection(self):
        trips = self.rag.create_collection("Trips")
        self.rag.upload(b"The harbour gate opens at 06:30 every day.", "guide.txt", collection=trips.id)
        other = self.rag.create_collection("Other")
        self.assertIn(trips, self.rag.collections())
        self.assertTrue(self.rag.ask("When does the harbour gate open?", collections=[trips.id]).found)
        answer = self.rag.ask("When does the harbour gate open?", collections=[other.id])
        self.assertFalse(answer.found or answer.sources or answer.fully_supported)
        self.assertEqual(len(self.rag.documents(collection=trips.id)), 1)

    def test_a_question_can_leave_the_graph_out(self):
        self.rag.upload(b"The harbour gate opens at 06:30 every day.", "guide.txt")
        with patch.object(ReaderService, "ask", autospec=True, side_effect=ReaderService.ask) as asked:
            self.assertTrue(self.rag.ask("When does the harbour gate open?", use_graph=False).found)
            self.assertIs(asked.call_args.kwargs["use_graph"], False)

    def test_progress_while_uploading_and_asking(self):
        told = []
        self.rag.upload(b"The harbour gate opens at 06:30 every day.", "guide.txt",
                        on_progress=lambda status, percent: told.append((status, percent)))
        self.assertEqual(told[-1], ("done", 100))
        stages = []
        question = "When does the harbour gate open?"
        answer = self.rag.ask(question, on_progress=stages.append)
        self.assertEqual(stages[0], "search")
        self.assertEqual(answer.text, self.rag.ask(question).text)
        quote = answer.sentences[0].quotes[0]
        self.assertEqual((quote.text, quote.line, quote.source.document),
                         ("The harbour gate opens at 06:30 every day.", 1, "guide.txt"))
        self.assertTrue(answer.sources[0].found_by)
        self.assertTrue(self.rag.search(question)[0].found_by)

    def test_a_failure_while_following_an_answer_is_an_ordinary_error(self):
        with patch.object(self.app.answers, "query", side_effect=ProviderAuthenticationError("private detail")):
            with self.assertRaises(RagDevError) as caught:
                self.rag.ask("When?", on_progress=lambda stage: None)
        self.assertEqual(caught.exception.code, "provider_authentication_error")
        self.assertNotIn("private detail", str(caught.exception))
        self.tokens = []
        self.intercept = lambda request: httpx.Response(401, json={"error": {"code": "authentication_required"}}) \
            if "stream" in request.url.path else None
        with self.assertRaises(RagDevError):
            self.rag.ask("When?", on_progress=lambda stage: None)

    def test_passages_for_your_own_model_and_a_check_for_any_answer(self):
        self.rag.upload(b"The harbour gate opens at 06:30 every day.", "guide.txt")
        passages = self.rag.search("When does the harbour gate open?", limit=5)
        guide = next(item for item in passages if item.name == "guide.txt")
        self.assertIn("06:30", guide.text)
        checked = self.rag.verify(["The gate opens at 09:00."], {"guide": guide.text})
        self.assertEqual(checked, [("The gate opens at 09:00.", "unsupported")])

    def test_a_file_that_cannot_be_processed_is_reported(self):
        for content, name, status in ((b"MZ", "program.exe", 415), (b"", "empty.txt", 422)):
            with self.subTest(name=name), self.assertRaises(RagDevError) as caught:
                self.rag.upload(content, name)
            self.assertEqual(caught.exception.status, status)
        with self.assertRaises(ValueError):
            self.rag.upload(b"no name")

    def test_a_failed_job_is_an_error_not_a_ready_document(self):
        self.intercept = lambda request: (httpx.Response(200, json={"status": "failed", "error_code": "ocr_required"})
                                          if "/jobs/" in request.url.path else None)
        with self.assertRaises(RagDevError) as caught:
            self.rag.upload(b"Some text.", "scan.txt")
        self.assertEqual(caught.exception.code, "ocr_required")


class ConnectionTests(ClientCase):
    def test_one_sign_in_serves_many_requests_and_an_ended_one_is_renewed_once(self):
        self.rag.documents()
        self.rag.documents()
        self.assertEqual(self.seen.count(("POST", "/token")), 1)
        self.tokens = ["ended-token", "ended-token"]
        self.rag._token = "ended-token"
        with self.assertRaises(RagDevError) as caught:
            self.rag.documents()
        self.assertEqual(caught.exception.status, 401)
        self.assertEqual(self.seen.count(("POST", "/token")), 2)

    def test_a_disabled_app_gets_a_plain_message(self):
        self.tokens = []
        with self.assertRaises(RagDevError) as caught:
            self.rag.documents()
        self.assertEqual(caught.exception.code, "sign_in_refused")

    def test_a_busy_server_is_asked_again_and_a_refusal_is_not(self):
        replies = [httpx.Response(503, headers={"Retry-After": "5"}, json={}), None]
        self.intercept = lambda _: replies.pop(0)
        self.assertEqual(self.rag.documents(), [])
        self.slept.assert_called_once_with(5.0)
        self.slept.reset_mock()  # Asking earlier than the server said would only be refused again.
        replies = [httpx.Response(429, headers={"Retry-After": "52"}, json={}), None]
        self.intercept = lambda _: replies.pop(0)
        self.assertEqual(self.rag.documents(), [])
        self.slept.assert_called_once_with(52.0)
        self.intercept = lambda _: httpx.Response(503, json={"error": {"code": "busy", "message": "Busy"}})
        with self.assertRaises(RagDevError) as caught:
            self.rag.documents()
        self.assertEqual((caught.exception.status, caught.exception.code), (503, "busy"))
        self.seen.clear()
        self.intercept = lambda _: httpx.Response(403, json={"error": {"code": "no", "message": "No"}})
        with self.assertRaises(RagDevError):
            self.rag.documents()
        self.assertEqual(len(self.seen), 1)

    def test_making_or_deleting_is_not_done_twice_when_its_reply_was_withheld(self):
        def withheld(status, code):
            def reply(request):
                if request.method in {"POST", "DELETE"} and request.url.path != "/token":
                    self.client.request(request.method, request.url.raw_path.decode(), content=request.read(),
                                        headers={key: value for key, value in request.headers.items() if key != "host"})
                    return httpx.Response(status, json={"error": {"code": code, "message": "Withheld"}})
            return reply
        document = self.rag.upload(b"The gate opens at nine.", "gate.txt")
        for status, code in ((503, "identity_unavailable"), (401, "authorization_revoked")):
            for work in (lambda: self.rag.create_collection(f"Plans {status}"), lambda: self.rag.delete(document.id)):
                self.intercept = withheld(status, code)
                self.seen.clear()
                with self.subTest(code=code), self.assertRaises(RagDevError) as caught:
                    work()
                self.assertEqual((caught.exception.code, len(self.seen)), (code, 1))
        # Refused before anything was done, so it is safe to ask again.
        replies = [httpx.Response(429, json={"error": {"code": "rate_limited", "message": "Slow down"}}), None]
        self.intercept = lambda _: replies.pop(0)
        self.assertEqual(self.rag.create_collection("Budget").name, "Budget")

    def test_waiting_ends_when_it_was_told_to(self):
        clock = [0.0]
        self.slept.side_effect = lambda seconds: clock.__setitem__(0, clock[0] + seconds)
        self.rag._access_token()
        self.rag._expires = 10.0 ** 9
        self.intercept = lambda request: httpx.Response(503, headers={"Retry-After": "30"}, json={})
        with patch("rag_developer_kit_client.time.monotonic", side_effect=lambda: clock[0]):
            with self.assertRaises(RagDevError) as caught:
                self.rag._wait("job", 5.0, "It could not be processed")
        self.assertEqual(caught.exception.code, "timeout")
        self.assertLessEqual(clock[0], 5.5)

    def test_a_file_is_sent_again_in_full_when_the_server_was_busy(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "gate.txt"
            path.write_text("The gate opens at nine.", encoding="utf-8")
            sizes = []

            def busy_once(request):
                if request.url.path == "/v1/documents":
                    sizes.append(len(request.read()))
                    if len(sizes) == 1:
                        return httpx.Response(503, json={})
            self.intercept = busy_once
            self.assertEqual(self.rag.upload(path).status, "ready")
            self.assertGreater(sizes[0], 23)
            self.assertEqual(sizes[0], sizes[1])

    def test_a_setup_mistake_is_reported_at_once(self):
        self.intercept = lambda request: httpx.Response(503, json={"error": {
            "code": "provider_authentication_error", "message": "Ask the administrator"}})
        with self.assertRaises(RagDevError) as caught:
            self.rag.ask("When does the gate open?")
        self.assertEqual(caught.exception.code, "provider_authentication_error")
        self.slept.assert_not_called()

    def test_an_unreachable_or_confused_server_gives_one_kind_of_error(self):
        def unreachable(_):
            raise httpx.ConnectError("refused")
        for intercept in (unreachable, lambda _: httpx.Response(502, text="<html>"),
                          lambda _: httpx.Response(200, json=[]), lambda _: httpx.Response(500, json={"error": "x"})):
            self.intercept = intercept
            with self.subTest(intercept=intercept), self.assertRaises(RagDevError):
                self.rag.documents()

    def test_the_secret_is_never_shown_or_sent_over_an_unprotected_address(self):
        self.assertNotIn("fixture-app-secret", repr(self.rag))
        for url, token_url in (("http://rag.example.com", "https://auth.example.com/token"),
                               ("https://rag.example.com", "http://auth.example.com/token")):
            with self.subTest(url=url), self.assertRaises(ValueError):
                RagDev(url, "app", "secret", token_url)

    def test_settings_come_from_the_private_file_or_the_environment(self):
        values = {"api_url": "https://rag.example.com", "client_id": "app-x", "client_secret": "s",
                  "token_url": "https://auth.example.com/token"}
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "app.json"
            path.write_text(json.dumps(values), encoding="utf-8")
            with RagDev.from_file(path) as rag:
                self.assertIn("app-x", repr(rag))
        with patch.dict("os.environ", {"RAGDEV_URL": values["api_url"], "RAGDEV_CLIENT_ID": "app-y",
                                       "RAGDEV_CLIENT_SECRET": "s", "RAGDEV_TOKEN_URL": values["token_url"]}):
            with RagDev.from_env() as rag:
                self.assertIn("app-y", repr(rag))

    def test_previous_client_and_environment_warn_and_still_work(self):
        with self.assertWarnsRegex(FutureWarning, "rag_developer_kit_client"):
            from graphmind_client import GraphMind, GraphMindError
        self.assertIs(GraphMind, RagDev)
        self.assertIs(GraphMindError, RagDevError)
        legacy = {"GRAPHMIND_URL": "http://localhost", "GRAPHMIND_CLIENT_ID": "previous",
                  "GRAPHMIND_CLIENT_SECRET": "fixture", "GRAPHMIND_TOKEN_URL": TOKEN_URL}
        with patch.dict("os.environ", legacy, clear=True), self.assertWarnsRegex(FutureWarning, "RAGDEV_"):
            with RagDev.from_env(transport=httpx.MockTransport(self.serve)) as client:
                self.assertEqual(client.documents(), [])


if __name__ == "__main__":
    unittest.main()
