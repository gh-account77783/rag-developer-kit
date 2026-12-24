"""Use a RAG Developer Kit server from Python: upload documents and get answers with checked sources.

    from rag_developer_kit_client import RagDev

    rag = RagDev.from_file("app.json")       # what `apps create` printed
    rag.upload("contract.pdf")
    answer = rag.ask("When does the contract end?")
    for sentence in answer.sentences:
        print(sentence.support, sentence.text, [source.locator for source in sentence.sources])
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import threading
import time
import warnings
from typing import Any

import httpx

__all__ = ["Answer", "Citation", "Collection", "Document", "Passage", "Quote", "RagDev", "RagDevError",
           "Sentence"]
__version__ = "0.3.3"

_BUSY = {429, 503}
_LONGEST_WAIT = 65.0  # A request limit counts by the minute, so a server asks for at most 60 seconds.
# Problems with the server's setup, which asking again cannot solve.
_NEEDS_OPERATOR = {
    "configuration_error", "provider_authentication_error", "embedding_authentication_error",
    "embedding_dimension_mismatch", "embedding_fingerprint_mismatch",
}

# The server says these before it does anything.
_REFUSED_AT_ONCE = {"rate_limited", "query_capacity_exceeded", "job_queue_full"}


class RagDevError(Exception):
    """A request failed. ``status`` is the HTTP status, or 0 when no reply explains it."""

    def __init__(self, message: str, *, status: int = 0, code: str = "unavailable") -> None:
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class Collection:
    id: str
    name: str


@dataclass(frozen=True)
class Document:
    id: str
    name: str
    status: str  # "processing", "ready" or "failed"
    collection_id: str
    version_id: str | None = None
    error_code: str | None = None
    warnings: tuple[str, ...] = ()
    update: str | None = None  # "processing" or "failed" while a newer upload is not in use yet.


@dataclass(frozen=True)
class Citation:
    """The exact place in one version of a document that a sentence rests on."""

    id: str
    document_id: str
    version_id: str
    document: str
    locator: str  # For example "page 4"
    excerpt: str = field(repr=False)
    found_by: tuple[str, ...] = ()  # Why it was chosen: "words", "meaning", "facts", "link" or "context"
    collection: str = ""  # Where it belongs, when you can read another file of the same name


@dataclass(frozen=True)
class Quote:
    """The exact words of a source that a sentence rests on."""

    source: Citation
    text: str
    line: int | None = None  # In the original, for plain text and Markdown files


@dataclass(frozen=True)
class Sentence:
    text: str
    support: str  # "supported", "unsupported" or "unchecked"
    sources: tuple[Citation, ...]
    quotes: tuple[Quote, ...] = ()

    @property
    def supported(self) -> bool:
        return self.support == "supported"


@dataclass(frozen=True)
class Answer:
    text: str
    found: bool  # False when the documents do not contain an answer
    sentences: tuple[Sentence, ...]
    sources: tuple[Citation, ...]
    request_id: str
    raw: dict[str, Any] = field(repr=False)

    @property
    def fully_supported(self) -> bool:
        return self.found and bool(self.sentences) and all(item.supported for item in self.sentences)


@dataclass(frozen=True)
class Passage:
    document_id: str
    version_id: str
    name: str
    locator: str
    text: str
    score: float
    found_by: tuple[str, ...] = ()
    collection: str = ""  # As for a citation


def _body(reply: httpx.Response) -> dict[str, Any] | None:
    try:
        body = reply.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) else None


def _problem(reply: httpx.Response) -> dict[str, Any]:
    problem = (_body(reply) or {}).get("error")
    return problem if isinstance(problem, dict) else {}


def _events(lines: Iterable[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Server-sent events, each as its name and data."""
    name, data = "", ""
    for line in lines:
        if line.startswith("event:"):
            name = line[6:].strip()
        elif line.startswith("data:"):
            data += line[5:].strip()
        elif not line and data:
            yield name, json.loads(data)
            name, data = "", ""


class RagDev:
    """A connection for one app. Safe to share between threads."""

    def __init__(self, url: str, client_id: str, client_secret: str, token_url: str, *,
                 timeout: float = 300.0, retries: int = 3, transport: httpx.BaseTransport | None = None) -> None:
        for address in (url, token_url):
            parts = httpx.URL(address)
            if parts.scheme != "https" and parts.host not in {"localhost", "127.0.0.1", "::1"}:
                raise ValueError("Use an https address; plain http is only for this computer")
        self.url = url.rstrip("/")
        self._token_url = token_url
        self._credentials = {"client_id": client_id, "client_secret": client_secret}
        self._retries = retries
        self._token, self._expires = "", 0.0
        self._lock = threading.Lock()
        self._http = httpx.Client(timeout=timeout, transport=transport)

    @classmethod
    def from_file(cls, path: str | os.PathLike[str], **options: Any) -> RagDev:
        """Read the private file made by ``apps create``."""
        values = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return cls(values["api_url"], values["client_id"], values["client_secret"], values["token_url"], **options)

    @classmethod
    def from_env(cls, **options: Any) -> RagDev:
        """Read RAGDEV_URL, RAGDEV_CLIENT_ID, RAGDEV_CLIENT_SECRET and RAGDEV_TOKEN_URL."""
        names = ("URL", "CLIENT_ID", "CLIENT_SECRET", "TOKEN_URL")
        # Never send an old secret to a partially configured new authority.
        prefix = "RAGDEV_"
        if not any(prefix + key in os.environ for key in names) and any(
            "GRAPHMIND_" + key in os.environ for key in names
        ):
            warnings.warn("GRAPHMIND_ is deprecated. Use RAGDEV_ before 0.4.", FutureWarning, stacklevel=2)
            prefix = "GRAPHMIND_"
        return cls(*(os.environ[prefix + key] for key in names), **options)

    def __repr__(self) -> str:
        return f"RagDev(url={self.url!r}, client_id={self._credentials['client_id']!r})"

    def __enter__(self) -> RagDev:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # Asking -----------------------------------------------------------------

    def ask(self, question: str, *, collections: Iterable[str] | None = None, documents: Iterable[str] = (),
            remove_unsupported: bool = False, use_graph: bool = True,
            on_progress: Callable[[str], None] | None = None) -> Answer:
        """Answer from your documents, optionally only from some of them (by id).

        ``use_graph=False`` leaves out passages found through connected facts. ``on_progress`` is
        called with each stage as it begins: search, ranking, facts, answer and check. The answer
        itself always comes whole, after its sentences were checked.
        """
        body: dict[str, Any] = {"question": question, "document_ids": list(documents),
                                "unsupported": "remove" if remove_unsupported else "label", "use_graph": use_graph}
        if collections is not None:
            body["collection_ids"] = list(collections)
        raw = self._call("POST", "/answer", json=body) if on_progress is None else self._follow(body, on_progress)
        sources = {item["citation_id"]: Citation(item["citation_id"], item["document_id"], item["version_id"],
                                                 item["display_name"], item["locator"], item["excerpt"],
                                                 tuple(item.get("found_by", ())), item.get("collection", ""))
                   for item in raw["citations"]}
        sentences = tuple(Sentence(item["text"], item["support"],
                                   tuple(sources[name] for name in item["citation_ids"] if name in sources),
                                   tuple(Quote(sources[part["citation_id"]], part["text"], part.get("line"))
                                         for part in item.get("quotes", ()) if part["citation_id"] in sources))
                          for item in raw["sentences"])
        return Answer(raw["answer"], raw["outcome"] == "answer", sentences, tuple(sources.values()),
                      raw["request_id"], raw)

    def search(self, question: str, *, collections: Iterable[str] | None = None, documents: Iterable[str] = (),
               limit: int = 10, use_graph: bool = True) -> list[Passage]:
        """The passages an answer would come from, best first, for your own model to use."""
        body: dict[str, Any] = {"question": question, "document_ids": list(documents), "limit": limit,
                                "use_graph": use_graph}
        if collections is not None:
            body["collection_ids"] = list(collections)
        return [Passage(item["document_id"], item["version_id"], item["display_name"], item["locator"],
                        item["text"], item["score"], tuple(item.get("found_by", ())), item.get("collection", ""))
                for item in self._call("POST", "/search", json=body)["passages"]]

    def verify(self, sentences: Iterable[str | tuple[str, Iterable[str]]], sources: dict[str, str], *,
               question: str = "") -> list[tuple[str, str]]:
        """Check sentences written anywhere against sources you give (id to text).

        A sentence may name the ids of its sources as (text, ids); otherwise all are used.
        Returns (sentence, "supported" | "unsupported" | "unchecked") for each.
        """
        given = [{"text": item} if isinstance(item, str) else {"text": item[0], "source_ids": list(item[1])}
                 for item in sentences]
        reply = self._call("POST", "/verify", json={"question": question, "sentences": given, "sources": [
            {"source_id": key, "text": text} for key, text in sources.items()]})
        return [(item["text"], item["support"]) for item in reply["sentences"]]

    # Documents ----------------------------------------------------------------

    def upload(self, file: str | os.PathLike[str] | bytes, name: str | None = None, *,
               collection: str | None = None, wait: bool = True, timeout: float = 600.0,
               on_progress: Callable[[str, int], None] | None = None) -> Document:
        """Add a PDF, Word, text, Markdown or CSV file. The same name in a collection replaces it.

        Waits until it can be searched, unless ``wait`` is false. While waiting, ``on_progress`` is
        called with the status, "queued" or "running", and how much is done in percent.
        """
        fields = {"collection_id": collection} if collection else None
        if isinstance(file, bytes):
            if not name:
                raise ValueError("Give a name, such as report.pdf, when uploading bytes")
            reply = self._call("POST", "/documents", files={"file": (name, file)}, data=fields)
        else:
            name = name or Path(file).name
            with Path(file).open("rb") as content:  # Sent as it is read, so a large file needs no memory.
                reply = self._call("POST", "/documents", files={"file": (name, content)}, data=fields)
        document = self._document(reply["document"], reply["warnings"])
        if not wait:
            return document
        self._wait(reply["job"]["job_id"], timeout, f"{name} could not be processed", on_progress)
        return self._document(self._call("GET", f"/documents/{document.id}"), reply["warnings"])

    def documents(self, *, collection: str | None = None) -> list[Document]:
        reply = self._call("GET", "/documents", params={"collection_id": collection} if collection else None)
        return [self._document(item) for item in reply["documents"]]

    def document(self, document_id: str) -> Document:
        return self._document(self._call("GET", f"/documents/{document_id}"))

    def delete(self, document_id: str, *, wait: bool = True, timeout: float = 600.0) -> None:
        """Hide a document at once and erase its text. Waits for the erasure unless ``wait`` is false."""
        job = self._call("DELETE", f"/documents/{document_id}", repeatable=False)
        if wait:
            self._wait(job["job_id"], timeout, "The document is hidden but could not be erased")

    # Collections ----------------------------------------------------------------

    def collections(self) -> list[Collection]:
        return [Collection(item["collection_id"], item["name"])
                for item in self._call("GET", "/collections")["collections"]]

    def create_collection(self, name: str) -> Collection:
        reply = self._call("POST", "/collections", repeatable=False, json={"name": name})
        return Collection(reply["collection_id"], reply["name"])

    # Plumbing ----------------------------------------------------------------

    @staticmethod
    def _document(item: dict[str, Any], warnings: Iterable[str] = ()) -> Document:
        return Document(item["document_id"], item["name"], item["status"], item["collection_id"],
                        item.get("version_id"), item.get("error_code"), tuple(warnings),
                        (item.get("update") or {}).get("status"))

    def _wait(self, job_id: str, timeout: float, failure: str,
              on_progress: Callable[[str, int], None] | None = None) -> None:
        deadline = time.monotonic() + timeout
        late = f"{failure} within {timeout:g} seconds"
        told: tuple[str, int] | None = None
        while True:
            try:
                job = self._call("GET", f"/jobs/{job_id}", deadline=deadline)
            except RagDevError as exc:
                if time.monotonic() >= deadline:
                    raise RagDevError(late, code="timeout") from exc
                raise
            now = ("done" if job["status"] == "succeeded" else job["status"], job.get("progress", 0))
            if on_progress is not None and now != told and job["status"] != "failed":
                on_progress(*now)
                told = now
            if job["status"] == "succeeded":
                return
            if job["status"] == "failed":
                raise RagDevError(f"{failure}: {job['error_code']}", code=job["error_code"] or "failed")
            if time.monotonic() >= deadline:
                raise RagDevError(late, code="timeout")
            time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))

    def _access_token(self, *, renew: bool = False) -> str:
        with self._lock:
            if renew or time.monotonic() >= self._expires:
                reply = self._send("POST", self._token_url,
                                   data={"grant_type": "client_credentials", **self._credentials})
                if reply.status_code in {400, 401}:
                    raise RagDevError("The app's id or secret was refused; it may be disabled",
                                         status=401, code="sign_in_refused")
                if reply.status_code != 200:
                    raise RagDevError("Sign-in is unavailable", status=reply.status_code)
                values = reply.json()
                self._token = values["access_token"]
                self._expires = time.monotonic() + max(0, int(values.get("expires_in", 60)) - 15)
            return self._token

    def _send(self, method: str, url: str, **options: Any) -> httpx.Response:
        try:
            return self._http.request(method, url, **options)
        except httpx.TimeoutException as exc:
            raise RagDevError(f"{url} did not reply in time", code="timeout") from exc
        except httpx.HTTPError as exc:
            raise RagDevError(f"{url} could not be reached") from exc

    def _follow(self, body: dict[str, Any], on_progress: Callable[[str], None]) -> dict[str, Any]:
        """Ask on the streaming route. Only a refusal before the work began is repeated."""
        token, renewed, attempt = self._access_token(), False, 0
        while True:
            try:
                with self._http.stream("POST", f"{self.url}/v1/answer/stream", json=body,
                                       headers={"Authorization": f"Bearer {token}"}) as reply:
                    if reply.is_success:
                        for name, data in _events(reply.iter_lines()):
                            if name == "progress":
                                on_progress(data["stage"])
                            elif name == "answer":
                                return data
                            elif name == "error":
                                problem = data["error"]
                                raise RagDevError(problem["message"], status=data["status"], code=problem["code"])
                        raise RagDevError("The connection ended before the answer")
                    reply.read()
            except httpx.TimeoutException as exc:
                raise RagDevError("The answer did not come in time", code="timeout") from exc
            except httpx.HTTPError as exc:
                raise RagDevError(f"{self.url} could not be reached") from exc
            if reply.status_code == 401 and not renewed:
                token, renewed = self._access_token(renew=True), True
                continue
            problem = _problem(reply)
            if reply.status_code in _BUSY and attempt < self._retries and problem.get("code") not in _NEEDS_OPERATOR:
                attempt += 1
                wait = reply.headers.get("Retry-After", "")
                time.sleep(min(float(wait) if wait.isdecimal() else 2.0 * attempt, _LONGEST_WAIT))
                continue
            raise RagDevError(problem.get("message", f"The server replied {reply.status_code}"),
                              status=reply.status_code, code=problem.get("code", "unexpected_reply"))

    def _call(self, method: str, path: str, *, repeatable: bool = True, deadline: float | None = None,
              **options: Any) -> dict[str, Any]:
        """One request, repeated where that is safe.

        The server checks access once more after the work, and may then withhold the reply. Reading, asking
        and uploading the same file can simply be done again. Making a collection or deleting cannot, so
        those are only repeated when the server refused before it began.
        """
        left = lambda: float("inf") if deadline is None else max(0.0, deadline - time.monotonic())
        token = self._access_token()
        renewed = False
        attempt = 0
        while True:
            if deadline is not None:
                options["timeout"] = max(1.0, min(left(), 60.0))
            reply = self._send(method, f"{self.url}/v1{path}", headers={"Authorization": f"Bearer {token}"}, **options)
            code = _problem(reply).get("code")
            if reply.status_code == 401 and not renewed and (repeatable or code == "authentication_required"):
                token, renewed = self._access_token(renew=True), True
                continue
            if (reply.status_code in _BUSY and attempt < self._retries and code not in _NEEDS_OPERATOR
                    and (repeatable or code in _REFUSED_AT_ONCE) and left() > 0):
                attempt += 1
                wait = reply.headers.get("Retry-After", "")
                time.sleep(min(float(wait) if wait.isdecimal() else 2.0 * attempt, _LONGEST_WAIT, left()))
                continue
            break
        body = _body(reply)
        if reply.is_success and body is not None:
            return body
        problem = _problem(reply)
        raise RagDevError(problem.get("message", f"The server replied {reply.status_code}"),
                             status=reply.status_code, code=problem.get("code", "unexpected_reply"))
