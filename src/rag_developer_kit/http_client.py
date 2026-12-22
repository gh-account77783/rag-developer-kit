"""Small JSON-over-HTTP transport shared by model adapters."""

from __future__ import annotations

import http.client
import json
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

from .tls import open_service


LARGEST_REPLY = 64 * 1024 * 1024  # Several times what the largest batch of vectors needs.


class HttpClientError(Exception):
    """Internal transport error whose text never includes response bodies or credentials."""


@dataclass(frozen=True, slots=True)
class HttpStatusError(HttpClientError):
    status: int
    # What the service said. It may quote a document, so only the operator's model check shows it.
    reason: str = field(default="", repr=False, compare=False)

    def __str__(self) -> str:
        return f"HTTP request failed with status {self.status}"


class HttpTimeoutError(HttpClientError):
    pass


class HttpUnavailableError(HttpClientError):
    pass


class HttpPayloadError(HttpClientError):
    pass


class JsonTransport(Protocol):
    def request_json(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any] | None,
        timeout: float,
    ) -> dict[str, Any]: ...


def _reason(body: bytes, headers: dict[str, str]) -> str:
    """The provider's explanation in one short line, without the credential it was sent."""
    try:
        found = json.loads(body.decode("utf-8"))
    except ValueError:
        return ""
    if isinstance(found, dict) and isinstance(found.get("error"), dict):
        found = found["error"]
    if not isinstance(found, dict):
        return ""
    text = next((found[name] for name in ("detail", "message", "error", "title")
                 if isinstance(found.get(name), str) and found[name]), "")
    for value in headers.values():
        secret = value.removeprefix("Bearer ")
        if len(secret) >= 8:
            text = text.replace(secret, "[removed]")
    return re.sub(r"[\s\x00-\x1f\x7f-\x9f]+", " ", text).strip()[:200]


class UrllibJsonTransport:
    def request_json(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        payload: dict[str, Any] | None,
        timeout: float,
    ) -> dict[str, Any]:
        body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with open_service(request, timeout=timeout) as response:
                raw = response.read(LARGEST_REPLY + 1)
        except urllib.error.HTTPError as exc:
            try:
                said = exc.read(16_384)
            except (OSError, http.client.HTTPException):
                said = b""
            finally:
                exc.close()
            raise HttpStatusError(int(exc.code), _reason(said, headers)) from exc
        except (TimeoutError, socket.timeout) as exc:
            raise HttpTimeoutError("HTTP request timed out") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise HttpUnavailableError("HTTP endpoint is unavailable") from exc
        if len(raw) > LARGEST_REPLY:
            raise HttpPayloadError("HTTP endpoint returned more than its limit")
        try:
            decoded = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise HttpPayloadError("HTTP endpoint returned invalid JSON") from exc
        if not isinstance(decoded, dict):
            raise HttpPayloadError("HTTP endpoint returned a non-object JSON payload")
        return decoded
