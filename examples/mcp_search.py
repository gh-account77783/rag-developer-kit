"""Call this server's stateless JSON MCP endpoint with an existing OAuth grant."""
from getpass import getpass
import sys

import httpx

VERSION = "2025-11-25"


def run(client, token, question):
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}

    def send(method, params, request_id=None):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            body["id"] = request_id
        response = client.post("/mcp", json=body, headers=headers)
        response.raise_for_status()
        if request_id is not None:
            return response.json()["result"]

    hello = send("initialize", {"protocolVersion": VERSION, "capabilities": {},
                                "clientInfo": {"name": "harbour", "version": "1"}}, 1)
    if hello["protocolVersion"] != VERSION:
        raise RuntimeError("Unsupported protocol version")
    headers["Mcp-Protocol-Version"] = VERSION
    send("notifications/initialized", {})
    result = send("tools/call", {"name": "search_documents", "arguments": {"query": question}}, 2)
    if result["isError"]:
        raise RuntimeError("Search failed")
    return result["structuredContent"]["results"]


if __name__ == "__main__":
    url = httpx.URL(sys.argv[1])
    if url.scheme != "https" and not (url.scheme == "http" and url.host in {"localhost", "127.0.0.1", "::1"}):
        sys.exit("Use the trusted server's HTTPS address.")
    with httpx.Client(base_url=url, timeout=60) as http:
        for hit in run(http, getpass("MCP access token: "), "When does the harbour gate open?"):
            print(hit["document_id"], hit["version_id"], hit["locator"])
