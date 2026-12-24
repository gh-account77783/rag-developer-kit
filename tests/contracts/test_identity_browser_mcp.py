from __future__ import annotations

import asyncio
import json
import re
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path

from tests.support.paths import REPOSITORY
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from starlette.testclient import TestClient

from rag_developer_kit.access import HOST_ACCESS
from rag_developer_kit.config import Settings
from rag_developer_kit.domain import (
    AdapterStatus,
    Chunk,
    Document,
    Evidence,
    Outcome,
    QueryResult,
    Version,
    VersionStatus,
)
from rag_developer_kit.errors import (
    AccountStateError,
    ConfigurationError,
    DocumentNotFoundError,
    IdentityResponseError,
    IdentityUnavailableError,
)
from rag_developer_kit.identity import (
    FlowCookieSigner,
    IdentityPrincipal,
    KeycloakAdminClient,
    KeycloakAuthority,
    TokenSet,
    new_browser_flow,
)
from rag_developer_kit.product_server import create_product_server
from rag_developer_kit.reader import ReaderService


from tests.support.identity import (
    FakeAdminTransport, FakeApplication, FakeAuthority, FakeIdTokenValidator,
    FakeMetadata, FakeTransport, identity_settings, metadata_document,
)


class IdentityContractTests(unittest.IsolatedAsyncioTestCase):
    async def test_discovery_cannot_change_the_keycloak_origin(self):
        class OtherOrigin(FakeTransport):
            def request_json(self, *args, **kwargs):
                data = super().request_json(*args, **kwargs)
                data["token_endpoint"] = "https://other.example.test/token"
                return data

        with tempfile.TemporaryDirectory() as temporary:
            authority = KeycloakAuthority(identity_settings(Path(temporary)), transport=OtherOrigin())
            with self.assertRaises(IdentityResponseError):
                await authority.metadata()

    async def test_introspection_enforces_issuer_audience_scope_email_and_status(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            settings = identity_settings(Path(temporary))
            accepted = {
                "active": True,
                "iss": settings.identity_issuer_url,
                "aud": [settings.identity_resource_client_id, settings.identity_mcp_audience],
                "scope": "openid email ragdev:read",
                "sub": "user-1",
                "email": "Reader@Example.Test",
                "email_verified": True,
                "client_id": "ragdev-claude-code",
                "graphmind_status": "active",
                "exp": int(time.time()) + 300,
            }
            transport = FakeTransport(accepted)
            authority = KeycloakAuthority(
                settings, transport=transport, id_token_validator=FakeIdTokenValidator()
            )
            principal = await authority.verify_token("opaque-access-token")
            self.assertIsNotNone(principal)
            self.assertEqual(principal.email, "reader@example.test")
            introspection_call = transport.calls[-1][2]["form"]
            self.assertEqual(introspection_call["client_id"], "ragdev-resource")
            self.assertNotIn("opaque-access-token", repr(principal))

            for change in (
                {"active": False},
                {"iss": "https://foreign.example/realms/wrong"},
                {"aud": [settings.identity_resource_client_id]},
                {"scope": "openid email"},
                {"email_verified": False},
                {"graphmind_status": "deleted"},
                {"graphmind_status": "unknown-state"},
                {"exp": int(time.time()) - 1},
            ):
                with self.subTest(change=change):
                    transport.introspection = accepted | change
                    self.assertIsNone(await authority.verify_token("opaque-access-token"))

    async def test_code_exchange_validates_nonce_then_rechecks_eligibility(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            settings = identity_settings(Path(temporary))
            transport = FakeTransport(
                {
                    "active": True,
                    "iss": settings.identity_issuer_url,
                    "aud": [settings.identity_resource_client_id, settings.identity_mcp_audience],
                    "scope": "openid email ragdev:read",
                    "sub": "user-1",
                    "email": "reader@example.test",
                    "email_verified": True,
                    "client_id": settings.identity_browser_client_id,
                    "exp": int(time.time()) + 300,
                }
            )
            validator = FakeIdTokenValidator()
            authority = KeycloakAuthority(
                settings, transport=transport, id_token_validator=validator
            )
            tokens = await authority.exchange_code(
                code="one-time-code",
                redirect_uri=settings.public_base_url + "/auth/callback",
                code_verifier="pkce-verifier",
                nonce="expected-nonce",
            )
            self.assertEqual(tokens.access_token, "access-token")
            self.assertEqual(validator.calls, [("id-token", "expected-nonce")])
            token_form = next(call[2]["form"] for call in transport.calls if call[1].endswith("/token"))
            self.assertEqual(token_form["code_verifier"], "pkce-verifier")
            self.assertEqual(token_form["client_secret"], settings.identity_browser_client_secret)

    async def test_signing_out_ends_the_whole_session_and_not_only_our_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            settings, transport = identity_settings(Path(temporary)), FakeTransport()
            await KeycloakAuthority(settings, transport=transport).end_session("refresh-token")
            method, url, sent = transport.calls[-1]
            self.assertEqual((method, url.rsplit("/", 1)[-1]), ("POST", "logout"))
            self.assertEqual((sent["form"]["refresh_token"], sent["form"]["client_id"]),
                             ("refresh-token", settings.identity_browser_client_id))

    async def test_soft_delete_retains_user_and_revokes_sessions(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            transport = FakeAdminTransport()
            client = KeycloakAdminClient(identity_settings(Path(temporary)), transport=transport)
            result = await client.set_state("reader@example.test", "delete")
            self.assertEqual(result["status"], "deleted")
            methods = [method for method, _, _ in transport.calls]
            self.assertNotIn("DELETE", methods)
            update = next(call for call in transport.calls if call[0] == "PUT")[2]["payload"]
            self.assertFalse(update["enabled"])
            self.assertEqual(update["email"], "Reader@Example.Test")
            self.assertEqual(update["attributes"]["graphmind_status"], ["deleted"])
            self.assertIn("graphmind_deleted_at", update["attributes"])
            self.assertTrue(any(url.endswith("/users/account-1/logout") for _, url, _ in transport.calls))

            transport.user["attributes"] = {"graphmind_status": ["deleted"]}
            with self.assertRaises(AccountStateError):
                await client.set_state("reader@example.test", "enable")


class FlowAndConfigurationTests(unittest.TestCase):
    def test_signed_flow_expiry_tamper_and_safe_return_path(self) -> None:
        signer = FlowCookieSigner("x" * 40, lifetime_seconds=60)
        token = signer.seal({"state": "state", "return_to": "/chat"}, now=100)
        self.assertEqual(signer.open(token, now=120)["return_to"], "/chat")
        with self.assertRaises(IdentityResponseError):
            signer.open(token + "tamper", now=120)
        with self.assertRaises(IdentityResponseError):
            signer.open(token, now=161)
        self.assertEqual(new_browser_flow("//foreign.example")["return_to"], "/")

    def test_identity_settings_require_https_match_audience_and_redact_secrets(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            settings = identity_settings(Path(temporary))
            settings.validate(require_identity_secrets=True)
            diagnostics = settings.diagnostics()
            for name in (
                "identity_browser_client_secret",
                "identity_resource_client_secret",
                "identity_admin_client_secret",
                "identity_flow_signing_key",
            ):
                self.assertEqual(diagnostics[name], "<configured>")
            with self.assertRaises(ConfigurationError):
                replace(settings, public_base_url="http://public.example").validate()
            with self.assertRaises(ConfigurationError):
                replace(settings, identity_mcp_audience="https://rag.example.test/wrong").validate()


class ReaderContractTests(unittest.TestCase):
    def test_search_ask_and_active_only_bounded_fetch(self) -> None:
        reader = ReaderService(FakeApplication(), max_fetch_chars=30)
        search = reader.search_documents("safe", access=HOST_ACCESS, limit=1)
        self.assertEqual(search["results"][0]["document_id"], "doc-opaque")
        answer = reader.ask("question", access=HOST_ACCESS)
        self.assertEqual(answer["answer"], "Grounded answer")
        fetched = reader.fetch_document("doc-opaque", access=HOST_ACCESS, max_chars=30)
        self.assertTrue(fetched["truncated"])
        self.assertLessEqual(len(fetched["text"]), 30)
        with self.assertRaises(DocumentNotFoundError):
            reader.fetch_document("doc-opaque", access=HOST_ACCESS, version_id="stale-version")


class BrandTests(unittest.TestCase):
    def test_every_page_carries_the_installations_own_look_safely(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "brand.json").write_text('{"name": "Harbour <b>", "color": "#1a4d8f"}')
            (folder / "brand.css").write_text(":root{--brand:#1a4d8f}")
            (folder / "logo.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
            (folder / "secret.txt").write_text("not public")
            settings = replace(identity_settings(folder), brand_dir=folder)
            application = SimpleNamespace(settings=settings, answers=SimpleNamespace(), metadata=SimpleNamespace(), redis=None,
                                          worker_runs=lambda: True, sources=SimpleNamespace())
            _, app = create_product_server(settings, application, authority=FakeAuthority())
            with TestClient(app, base_url=settings.public_base_url) as client:
                page = client.get("/")
                self.assertIn("<h1>Harbour &lt;b&gt;</h1>", page.text)
                self.assertNotIn("<b>", page.text)
                for name, kind in (("brand.css", "text/css"), ("logo.svg", "image/svg+xml")):
                    link = re.search(rf'"(/assets/brand/{re.escape(name)}\?v=\w+)"', page.text)[1]
                    reply = client.get(link)
                    self.assertTrue(reply.headers["content-type"].startswith(kind))
                    self.assertIn("sandbox", reply.headers["content-security-policy"])
                self.assertIn('fill="#1a4d8f"', client.get("/favicon.ico").text)
                for name in ("secret.txt", "brand.json", "..%2Fsecret.txt"):
                    self.assertEqual(client.get("/assets/brand/" + name).status_code, 404, name)


class BrowserAndMCPContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.settings = identity_settings(Path(self.temporary.name))
        self.authority = FakeAuthority()
        self.server, self.app = create_product_server(
            self.settings, FakeApplication(), authority=self.authority
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_browser_pkce_callback_csrf_chat_plain_source_and_logout(self) -> None:
        with TestClient(self.app, base_url=self.settings.public_base_url) as client:
            landing = client.get("/")
            self.assertEqual(landing.status_code, 200)
            self.assertNotIn("Create account", landing.text)  # Accounts are made by an administrator.
            self.assertEqual(client.get("/signup", follow_redirects=False).status_code, 404)
            self.assertNotIn("reader+", landing.text)

            login = client.get("/login", follow_redirects=False)
            self.assertEqual(login.status_code, 303)
            query = parse_qs(urlparse(login.headers["location"]).query)
            self.assertEqual(query["code_challenge_method"], ["S256"])
            self.assertIn("HttpOnly", login.headers["set-cookie"])
            self.assertIn("Secure", login.headers["set-cookie"])

            callback = client.get(
                "/auth/callback",
                params={"code": "valid-code", "state": query["state"][0]},
                follow_redirects=False,
            )
            self.assertEqual(callback.status_code, 303)
            self.assertNotIn("access", callback.text)
            self.assertNotIn("access", callback.headers["location"])

            chat = client.get("/")
            self.assertIn("reader+&lt;unsafe&gt;@example.test", chat.text)
            csrf = client.cookies.get("ragdev_csrf")
            ask = client.post(
                "/api/ask",
                json={"question": "question"},
                headers={"Origin": self.settings.public_base_url, "X-RagDev-CSRF": csrf},
            )
            self.assertEqual(ask.status_code, 200, ask.text)
            self.assertEqual(ask.json()["answer"], "Grounded answer")

            denied = client.post(
                "/api/ask",
                json={"question": "question"},
                headers={"Origin": "https://foreign.example", "X-RagDev-CSRF": csrf},
            )
            self.assertEqual(denied.status_code, 403)

            source = client.get("/documents/doc-opaque?version_id=version-active")
            self.assertEqual(source.status_code, 200)
            self.assertEqual(source.headers["content-type"].split(";")[0], "text/plain")
            self.assertIn("<script>alert(1)</script>", source.text)

            logout = client.post(
                "/logout",
                json={},
                headers={"Origin": self.settings.public_base_url, "X-RagDev-CSRF": csrf},
            )
            self.assertEqual(logout.status_code, 200)
            self.assertEqual(self.authority.revoked, ["access"])
            # The session at the sign-in service ends too, whatever other page of it is open.
            self.assertEqual(self.authority.ended, ["refresh"])

    def test_a_sign_in_that_goes_wrong_ends_on_a_page_with_a_way_forward(self) -> None:
        with TestClient(self.app, base_url=self.settings.public_base_url) as client:
            for address, status in (("/auth/callback?error=access_denied", 401), ("/auth/callback", 400),
                                    ("/auth/callback?code=x&state=y", 400)):
                with self.subTest(address=address):
                    reply = client.get(address, follow_redirects=False)
                    self.assertEqual(reply.status_code, status)
                    self.assertTrue(reply.headers["content-type"].startswith("text/html"))
                    self.assertIn('href="/login"', reply.text)
                    self.assertIn("<h1>", reply.text)
                    self.assertNotIn("access_denied", reply.text)
            state = parse_qs(urlparse(client.get("/login", follow_redirects=False).headers["location"]).query)["state"][0]
            client.get("/auth/callback", params={"code": "valid-code", "state": state}, follow_redirects=False)
            # The Back button of somebody who is signed in leads home, whatever is left of the old attempt.
            back = client.get("/auth/callback?error=access_denied", follow_redirects=False)
            self.assertEqual((back.status_code, back.headers["location"]), (303, "/"))
            with patch.object(self.authority, "authorization_url", side_effect=IdentityUnavailableError("down")):
                down = client.get("/login?return_to=/documents", follow_redirects=False)
            self.assertEqual(down.status_code, 503)
            self.assertIn('href="/login?return_to=%2Fdocuments"', down.text)

    def test_every_page_has_its_own_address(self) -> None:
        with TestClient(self.app, base_url=self.settings.public_base_url) as client:
            self.assertEqual(client.get("/favicon.ico").headers["content-type"], "image/svg+xml")
            self.assertEqual(client.get("/assets/brand/logo.svg").status_code, 404)
            for address in ("/documents", "/admin"):
                self.assertIn(f'href="/login?return_to=%2F{address[1:]}"', client.get(address).text)
            state = parse_qs(urlparse(client.get("/login?return_to=/documents", follow_redirects=False)
                                      .headers["location"]).query)["state"][0]
            signed_in = client.get("/auth/callback", params={"code": "valid-code", "state": state}, follow_redirects=False)
            self.assertEqual(signed_in.headers["location"], "/documents")
            for address in ("/", "/documents", "/admin"):
                self.assertIn('id="ragdev-root"', client.get(address).text)

    def test_mcp_discovery_denial_and_portable_contracts(self) -> None:
        tool_names = {item.name for item in asyncio.run(self.server.list_tools())}
        self.assertEqual(tool_names, {"search_documents", "fetch_document", "ask", "list_documents"})
        templates = asyncio.run(self.server.list_resource_templates())
        self.assertEqual({str(item.uri_template) for item in templates}, {
            "graphmind://documents/{document_id}",
            "graphmind://documents/{document_id}/versions/{version_id}/pages/{page_number}",
            "ragdev://documents/{document_id}",
            "ragdev://documents/{document_id}/versions/{version_id}/pages/{page_number}",
        })

        with TestClient(self.app, base_url=self.settings.public_base_url) as client:
            denied = client.post(
                "/mcp",
                headers={"Accept": "application/json, text/event-stream"},
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "contract-test", "version": "1"},
                    },
                },
            )
            self.assertEqual(denied.status_code, 401)
            self.assertIn("resource_metadata=", denied.headers.get("www-authenticate", ""))

            metadata = client.get("/.well-known/oauth-protected-resource/mcp")
            self.assertEqual(metadata.status_code, 200, metadata.text)
            payload = metadata.json()
            self.assertEqual(payload["resource"], self.settings.identity_mcp_audience)
            self.assertEqual(payload["authorization_servers"], [self.authority.issuer_url])
            self.assertEqual(payload["scopes_supported"], ["ragdev:read"])

            initialized = client.post(
                "/mcp",
                headers={
                    "Accept": "application/json, text/event-stream",
                    "Authorization": "Bearer access",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "independent-sdk", "version": "1"},
                    },
                },
            )
            self.assertEqual(initialized.status_code, 200, initialized.text)
            self.assertIn("result", initialized.json())

            tools = client.post(
                "/mcp",
                headers={
                    "Accept": "application/json, text/event-stream",
                    "Authorization": "Bearer access",
                    "Mcp-Protocol-Version": "2025-11-25",
                },
                json={"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
            )
            self.assertEqual(tools.status_code, 200, tools.text)
            listed = {item["name"] for item in tools.json()["result"]["tools"]}
            self.assertEqual(listed, {"search_documents", "fetch_document", "ask", "list_documents"})

            called = client.post(
                "/mcp",
                headers={
                    "Accept": "application/json, text/event-stream",
                    "Authorization": "Bearer access",
                    "Mcp-Protocol-Version": "2025-11-25",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "search_documents", "arguments": {"query": "safe"}},
                },
            )
            self.assertEqual(called.status_code, 200, called.text)
            self.assertFalse(called.json()["result"]["isError"])
            for name, key in (("ask", "question"), ("search_documents", "query")):
                legacy = client.post("/mcp", headers={
                    "Accept": "application/json, text/event-stream", "Authorization": "Bearer access",
                    "Mcp-Protocol-Version": "2025-11-25",
                }, json={"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                         "params": {"name": name, "arguments": {key: "safe", "engine_id": "graphmind"}}})
                self.assertFalse(legacy.json()["result"]["isError"], legacy.text)
                self.assertIn("deprecated", legacy.json()["result"]["structuredContent"]["warning"])
            self.assertEqual(
                called.json()["result"]["structuredContent"]["results"][0]["document_id"],
                "doc-opaque",
            )

    def test_tracked_client_and_realm_templates_have_safe_defaults(self) -> None:
        repository = REPOSITORY
        client = json.loads((repository / ".mcp.json").read_text(encoding="utf-8"))
        definition = client["mcpServers"]["ragdev-remote"]
        self.assertEqual(definition["type"], "http")
        self.assertNotIn("headers", definition)
        self.assertEqual(definition["oauth"]["clientId"], "ragdev-claude-code")
        self.assertEqual(definition["oauth"]["callbackPort"], 8765)

        realm = json.loads(
            (repository / "deploy" / "keycloak" / "ragdev-realm.template.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertFalse(realm["registrationAllowed"])
        self.assertTrue(realm["verifyEmail"])
        self.assertFalse(realm["resetPasswordAllowed"])
        google = next(item for item in realm["identityProviders"] if item["alias"] == "google")
        self.assertFalse(google["enabled"])
        claude = next(item for item in realm["clients"] if item["clientId"] == "ragdev-claude-code")
        self.assertTrue(claude["publicClient"])
        self.assertEqual(claude["attributes"]["pkce.code.challenge.method"], "S256")

    def test_legacy_public_entry_points_are_retired(self) -> None:
        repository = REPOSITORY
        self.assertFalse((repository / "legacy").exists())
        self.assertFalse((repository / "deploy" / "legacy" / "deploy.sh").exists())
        self.assertFalse((repository / "mcp_server.py").exists())


if __name__ == "__main__":
    unittest.main()
