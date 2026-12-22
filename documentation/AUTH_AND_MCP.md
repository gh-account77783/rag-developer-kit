# Sign-in and MCP

## Connect an MCP client

Start with a reader account and a shared file. A private app's files are
visible only to that app and authorized administrators. For a simple test,
have an administrator upload `harbour.txt` with the gate opening time to the
shared library on the Documents page.

For Claude Code on a new local installation, run these two commands, then `/mcp`
inside Claude Code to sign in through the browser:

```sh
claude mcp add --transport http --client-id ragdev-claude-code --callback-port 8765 \
  ragdev http://localhost:8000/mcp
claude
```

For any other client, use these values and the steps below.

| Setting | New local installation |
| --- | --- |
| Server URL | `http://localhost:8000/mcp` |
| Client ID | `ragdev-claude-code` (public, no secret; any client may use it) |
| Redirect URI | `http://localhost:8765/callback` exactly |
| Scope | `ragdev:read` |
| Flow | Authorization code with PKCE S256 |

An installation upgraded from 0.1 keeps its client ID `graphmind-claude-code`
and scope `graphmind:read`. To use another redirect address, register your own
public client in Keycloak.

1. Select Streamable HTTP and the URL `http://localhost:8000/mcp` on the local
   installation. Use the public HTTPS origin for a remote service.
2. Discover authorization through `/.well-known/oauth-protected-resource/mcp`.
   Use the client ID and redirect URI above. Anonymous dynamic registration is
   disabled, so a client that insists on registering itself cannot connect.
3. Sign in through Keycloak in the browser. The grant must include the resource
   audience (the public URL ending in `/mcp`) and the configured read scope
   (`ragdev:read` on a new installation). Store the grant privately in the client.
4. Initialize the connection, list the tools and call `list_documents`.
   Search for “When does the harbour gate open?” and fetch the matching document
   by both IDs. Ask the question and compare the citation with the fetched text.

To exercise the wire protocol with an existing short-lived grant, install the
Python client package for its HTTP dependency, then run the
[search example](https://github.com/gh-account77783/rag-developer-kit/blob/master/examples/mcp_search.py)
as `python examples/mcp_search.py http://localhost:8000` from a checkout.
Use the hidden prompt for an access token issued for that server. Never paste
a password, app secret or refresh token there. The example implements the
server's JSON response mode using protocol version `2025-11-25`.

## Tool reference

| Tool | Inputs | Result |
| --- | --- | --- |
| `list_documents` | None | Visible active documents, engines and readiness. |
| `search_documents` | Required `query`, optional `limit` (8), `engine_id`, `document_ids`, `use_graph` | Ranked `results` with excerpts, document and version IDs, scores and locators. |
| `fetch_document` | Required `document_id`, optional `version_id` and `max_chars` (12000) | Bounded active document text. Pass the cited version to detect replacements. |
| `ask` | Required `question`, optional `engine_id`, `document_ids` and `use_graph` | Answer or insufficient evidence, citations and verification details. |

The default engine is `graph`. `use_graph` defaults to true. The 0.1 engine
name `graphmind` is deprecated. Treat an MCP tool result with `isError` as a
failure. Refresh expired authorization, and refresh the catalog if the source
changed. Tools provide read access only.

Read active text from `ragdev://documents/{document_id}` and available original
PDF pages as PNG from `ragdev://documents/{document_id}/versions/{version_id}/pages/{page_number}`.
Old `graphmind://` links are accepted during 0.2. A saved ID confers no access.

## Browser and service boundaries

Keycloak owns passwords, roles and grants. Browser sign-in starts at `/login`
and returns through `/auth/callback` with state, nonce and PKCE checks. Browser
writes require a valid session and CSRF protection. REST and MCP clients send
bearer tokens. Both use the same access rules and reader as the browser.
Introspection failure blocks access. A revoked grant can withhold a result even
if computation already started.

For an access error check the public origin, exact issuer (including the realm),
client registration, resource audience, clock, scope and account status. An
upgraded installation keeps its original realm and client IDs. Changing a
realm name by hand breaks existing grants. See [accounts and roles](operations.md).
