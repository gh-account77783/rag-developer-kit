"""The Admin page: administrators see how the installation is doing, and nobody else does."""
import json
import os
import time
from types import SimpleNamespace
from unittest.mock import patch

from rag_developer_kit import cli
from rag_developer_kit.errors import ProviderAuthenticationError
from rag_developer_kit.identity import KeycloakAdminClient
from rag_developer_kit.overview import known_people, remember_people
from rag_developer_kit.product_server import ACCESS_COOKIE
from tests.contracts.test_app_isolation import QUESTION
from tests.contracts.test_browser_library import LibraryCase

ACCOUNTS = [{"id": "1", "email": "boss@example.test", "role": "admin", "status": "active", "enabled": True},
            {"id": "2", "email": "left@example.test", "role": "reader", "status": "deleted", "enabled": False}]
APPS = [{"client_id": "app-invoices", "enabled": True}, {"client_id": "app-old", "enabled": False}]


class AdminPageTests(LibraryCase):
    def setUp(self):
        super().setUp()
        living = self.app.showing_life()
        living.__enter__()
        self.addCleanup(living.__exit__, None, None, None)
        for _ in range(100):
            if self.app.worker_runs():
                break
            time.sleep(0.05)

    def admin(self, token="web-admin"):
        return self.post("/api/admin", token, json={})

    def test_an_administrator_sees_how_it_is_doing(self):
        response = self.admin()
        self.assertEqual(response.status_code, 200, response.text)
        found = response.json()
        self.assertTrue(found["services"] and all(item["works"] for item in found["services"]), found["services"])
        self.assertEqual(found["files"]["failed"], 0)
        self.assertGreater(found["files"]["ready"], 0)
        self.assertNotIn("reranker", {item["name"] for item in found["services"]})
        self.assertEqual([item["use"] for item in found["models"]], ["answers", "search", "ranking"])
        self.assertEqual(found["models"][1]["model"], "")  # Searching without a model is said, not left out.
        self.assertIsNone(found["people"])
        self.assertEqual(found["facts"]["on"], False)

    def test_use_is_counted_by_app_and_for_people_together_only(self):
        ask = lambda token, question=QUESTION: self.client.post(
            "/v1/answer", headers={"Authorization": f"Bearer {token}"}, json={"question": question})
        for token in ("red-token", "red-token", "blue-token", "person-token"):
            self.assertEqual(ask(token).status_code, 200)
        self.assertEqual(self.post("/api/ask", "web-reader", json={"question": QUESTION}).status_code, 200)
        with patch.object(self.app.answers.provider, "answer", side_effect=ProviderAuthenticationError("no")), \
                self.assertLogs("rag_developer_kit.reader", "WARNING"):
            ask("red-token", QUESTION + " Please.")
        with patch.object(self.app.metadata, "note_question", side_effect=OSError), self.assertLogs("rag_developer_kit.reader", "WARNING"):
            self.assertEqual(ask("blue-token").status_code, 200)  # Counting never costs an answer.
        found = self.admin().json()["use"]
        self.assertEqual(found["days"], 30)
        self.assertEqual([(item["app"], item["asked"], item["failed"]) for item in found["callers"]],
                         [("red", 3, 1), ("", 2, 0), ("blue", 1, 0)])
        self.assertNotIn("person", json.dumps(found))
        self.assertGreaterEqual(found["callers"][0]["seconds"], 0)

    def test_old_counts_are_forgotten(self):
        store = self.app.metadata
        store.note_question("port", tokens=5)
        with store.transaction() as connection:
            for day in ("2020-01-01",):
                connection.execute("UPDATE questions_asked SET day = ?", (day,))
        store.note_question("port", tokens=7, unanswered=1)
        self.assertEqual([(item["asked"], item["tokens"], item["unanswered"]) for item in store.questions_asked(30)], [(1, 7, 1)])
        with store.connection() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM questions_asked").fetchone()[0], 1)

    def test_an_administrator_can_stop_and_restart_reading_new_files(self):
        self.app.facts.model = object()  # A fact model is configured; it is not asked anything here.
        self.assertTrue(self.admin().json()["facts"]["on"])
        for token, status in (("web-reader", 403), ("red-token", 401)):
            with self.subTest(token=token):
                self.assertEqual(self.post("/api/admin/facts", token, json={"on": False}).status_code, status)
        self.assertTrue(self.app.metadata.reading_facts())
        self.assertEqual(self.post("/api/admin/facts", json={"on": "no"}).status_code, 400)
        stopped = self.post("/api/admin/facts", json={"on": False})
        self.assertEqual(stopped.status_code, 200, stopped.text)
        self.assertFalse(self.app.metadata.reading_facts())
        self.assertFalse(self.admin().json()["facts"]["on"])
        self.assertEqual(self.post("/api/admin/facts", headers={"Origin": "https://evil.example.test"},
                                   json={"on": True}).status_code, 403)
        self.assertFalse(self.app.metadata.reading_facts())
        with patch.object(cli, "_settings", return_value=self.settings), \
                patch("sys.argv", ["ragdev", "facts", "on"]), patch("builtins.print") as printed:
            cli.main()
        self.assertEqual(json.loads(printed.call_args.args[0]), {"on": True})
        self.assertTrue(self.app.metadata.reading_facts())

    def test_an_administrator_can_stop_and_restart_checking_answers(self):
        self.assertEqual(self.admin().json()["checks"], {"on": True, "configured": True})
        for token, status in (("web-reader", 403), ("red-token", 401)):
            with self.subTest(token=token):
                self.assertEqual(self.post("/api/admin/checks", token, json={"on": False}).status_code, status)
        self.assertEqual(self.post("/api/admin/checks", json={"on": "no"}).status_code, 400)
        self.assertEqual(self.post("/api/admin/checks", headers={"Origin": "https://evil.example.test"},
                                   json={"on": False}).status_code, 403)
        self.assertTrue(self.app.metadata.checking_answers())
        stopped = self.post("/api/admin/checks", json={"on": False})
        self.assertEqual((stopped.status_code, stopped.json()), (200, {"on": False}))
        self.assertFalse(self.app.answers.checks_answers())
        self.assertFalse(self.admin().json()["checks"]["on"])
        for words, expected in ((["checks"], {"on": False}), (["checks", "on"], {"on": True})):
            with patch.object(cli, "_settings", return_value=self.settings), \
                    patch("sys.argv", ["ragdev", *words]), patch("builtins.print") as printed:
                cli.main()
            self.assertEqual(json.loads(printed.call_args.args[0]), expected)
        self.assertTrue(self.app.answers.checks_answers())

    def test_a_model_that_failed_is_not_shown_as_ready(self):
        def seen():
            found = self.admin().json()
            state = next(item for item in found["models"] if item["use"] == "answers")["last"]
            return state and state["code"], {item["name"]: item["works"] for item in found["services"]}["answer-provider"]

        self.assertEqual(seen(), (None, True))  # Not used yet.
        with patch.object(self.app.answers.provider, "answer", side_effect=ProviderAuthenticationError("Bad key abc")):
            self.app.answers.query("What is the ORCHID code?")
        self.assertEqual(seen(), ("provider_authentication_error", False))
        self.assertNotIn("Bad key", self.admin().text)
        self.app.answers.query("What is the ORCHID code?")
        self.assertEqual(seen(), ("", True))
        self.app.note_models((), "query_cancelled")  # Says nothing about a model.
        self.assertEqual(seen(), ("", True))

    def test_files_that_could_not_be_read_are_named(self):
        submission = self.app.ingestion.prepare_upload(b"Words", "bad.txt", collection_id="default")
        with patch.object(self.app.hybrid.vector, "upsert_version", side_effect=RuntimeError("broken store")):
            with self.assertRaises(Exception):
                self.app.jobs.run_job(submission.job.job_id)
        found = self.admin().json()
        self.assertEqual(found["failures"], [{"name": "bad.txt", "error_code": "internal_error"}])
        self.assertEqual(found["files"]["failed"], 1)

    def test_a_stopped_worker_is_shown(self):
        with patch.object(self.app, "worker_runs", return_value=False):
            works = {item["name"]: item["works"] for item in self.admin().json()["services"]}
        self.assertIs(works.pop("worker"), False)
        self.assertTrue(all(works.values()))

    def test_a_store_that_is_down_is_shown_and_the_page_still_works(self):
        down = SimpleNamespace(ping=lambda: 1 / 0, close=lambda: None)
        with patch.object(self.app, "redis", down):
            works = {item["name"]: item["works"] for item in self.admin().json()["services"]}
        self.assertIs(works.pop("redis"), False)
        self.assertTrue(all(works.values()))

    def test_nobody_else_sees_it(self):
        remember_people(self.settings, ACCOUNTS, APPS)
        for token, status in (("web-reader", 403), ("red-token", 401), ("", 401), ("unknown", 401)):
            with self.subTest(token=token):
                response = self.admin(token)
                self.assertEqual(response.status_code, status, response.text)
                self.assertNotIn("boss@example.test", response.text)
        self.assertEqual(self.post("/api/admin", headers={"Origin": "https://evil.example.test"}, json={}).status_code,
                         403)

    def test_only_an_administrator_is_offered_the_page(self):
        for token, offered in (("web-admin", True), ("web-reader", False)):
            self.client.cookies.clear()
            self.client.cookies.set(ACCESS_COOKIE, token)
            self.assertEqual('data-admin="yes"' in self.client.get("/").text, offered)

    def test_it_lists_people_and_apps_without_any_right_to_ask_for_them(self):
        remember_people(self.settings, ACCOUNTS, APPS)
        found = self.admin().json()["people"]
        self.assertEqual(found["accounts"], [{"email": "boss@example.test", "role": "admin", "active": True},
                                             {"email": "left@example.test", "role": "reader", "active": False}])
        self.assertEqual(found["apps"], [{"name": "invoices", "active": True}, {"name": "old", "active": False}])
        path = self.settings.data_dir / "people.json"
        if os.name == "posix":
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual([item.name for item in path.parent.glob(".*.tmp")], [])
        path.write_text("broken")
        self.assertIsNone(self.admin().json()["people"])

    def test_no_secret_is_shown(self):
        text = self.admin().text
        for name in ("identity_browser_client_secret", "identity_resource_client_secret", "identity_flow_signing_key",
                     "neo4j_password", "redis_password"):
            value = getattr(self.settings, name)
            if value:
                self.assertNotIn(value, text)


class HostCommandTests(LibraryCase):
    def run_command(self, *arguments, **failures):
        async def created(*_, **__):
            return {"email": "new@example.test", "one_time_password": "shown-once"}

        async def accounts(*_):
            if failures:
                raise failures["error"]
            return ACCOUNTS

        async def apps(*_):
            return APPS
        with patch.object(KeycloakAdminClient, "create_account", created), \
                patch.object(KeycloakAdminClient, "list_accounts", accounts), \
                patch.object(KeycloakAdminClient, "list_apps", apps), \
                patch.object(cli, "_settings", return_value=self.settings), \
                patch("sys.argv", ["ragdev", *arguments]), patch("builtins.print") as printed:
            cli.main()
        return " ".join(str(call.args[0]) for call in printed.call_args_list)

    def test_every_account_command_brings_the_page_up_to_date(self):
        self.assertIn("shown-once", self.run_command("accounts", "create", "new@example.test"))
        people = known_people(self.settings)
        self.assertEqual(len(people["accounts"]), 2)
        self.assertNotIn("shown-once", json.dumps(people))

    def test_a_password_is_shown_even_if_the_list_cannot_be_read(self):
        shown = self.run_command("accounts", "create", "new@example.test", error=OSError("down"))
        self.assertIn("shown-once", shown)
        self.assertIn("still shows the earlier list", shown)

