"""A provider's reason for refusing, kept for operators and out of ordinary messages."""
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
import unittest

from rag_developer_kit.http_client import HttpStatusError, UrllibJsonTransport

KEY = "fixture-secret-value"


class ReasonTests(unittest.TestCase):
    def refused(self, body: bytes) -> HttpStatusError:
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(400)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.handle_request, daemon=True).start()
        with self.assertRaises(HttpStatusError) as caught:
            UrllibJsonTransport().request_json("POST", f"http://127.0.0.1:{server.server_port}/", timeout=5,
                                               headers={"Authorization": f"Bearer {KEY}"}, payload={})
        return caught.exception

    def test_the_reason_is_found_in_the_usual_places(self):
        for body in ({"detail": "Function is degraded"}, {"message": "Function is degraded"},
                     {"error": {"message": "Function is degraded"}}, {"error": "Function is degraded"}):
            with self.subTest(body):
                self.assertEqual(self.refused(json.dumps(body).encode()).reason, "Function is degraded")
        for body in (b"<html>busy</html>", b"[1]", b"\xff", b""):
            with self.subTest(body):
                self.assertEqual(self.refused(body).reason, "")

    def test_the_reason_is_short_plain_and_never_part_of_the_message(self):
        found = self.refused(json.dumps({"detail": f"Bad key {KEY}\n\x1b[31m" + "x" * 900}).encode())
        self.assertNotIn(KEY, found.reason)
        self.assertNotIn("\n", found.reason)
        self.assertNotIn("\x1b", found.reason)
        self.assertLessEqual(len(found.reason), 200)
        self.assertEqual(str(found), "HTTP request failed with status 400")
        self.assertNotIn("Bad key", repr(found))


if __name__ == "__main__":
    unittest.main()
