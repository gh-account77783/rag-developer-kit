"""Shared reader operations used by browser and MCP interfaces."""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from contextlib import closing
from typing import Any

from .access import Access
from .errors import DocumentNotFoundError, QueryCancelledError, RagDevError, ReaderQueryError
from .rag.components.contracts import Outcome, QueryContext
from .rag.components.quoting import line_of, quotes
from .sources import SourceService

log = logging.getLogger(__name__)


class ReaderService:
    def __init__(self, application: Any, *, max_fetch_chars: int = 24_000, metrics: Any = None) -> None:
        self.application = application
        self.metrics = metrics
        self.cache = getattr(application, "cache", None)
        if self.cache is not None:
            self._configuration = json.dumps(application.settings.diagnostics(), sort_keys=True, default=str)
        self.max_fetch_chars = max_fetch_chars
        self.sources = getattr(application, "sources", None) or SourceService(application.metadata)

    @staticmethod
    def _evidence(item: Any) -> dict[str, Any]:
        return item.as_dict()

    def _readable(self, document_id: str, version_id: str | None, access: Access):
        """A document outside the caller's collections looks exactly like a missing one."""
        document, version = self.sources.active(document_id, version_id)
        if not access.can_read(document.collection_id):
            raise DocumentNotFoundError("Document is unavailable")
        return document, version

    def _context(self, engine_id: str, document_ids, access: Access, use_graph: bool = True) -> QueryContext:
        context = QueryContext(engine_id, document_ids, access.readable, use_graph)
        for identifier in context.document_ids:
            self._readable(identifier, None, access)
        return context

    def search_documents(self, query: str, *, access: Access, limit: int = 8,
                         cancel_event: threading.Event | None = None,
                         engine_id: str = "graph", document_ids: tuple[str, ...] = (),
                         use_graph: bool = True) -> dict[str, Any]:
        if limit not in range(1, 21):
            raise ValueError("limit must be between 1 and 20")
        evidence = self.application.answers.search(
            query, cancel_event=cancel_event,
            context=self._context(engine_id, document_ids, access, use_graph))[:limit]
        return {"query": query, "results": [self._evidence(item) for item in evidence]}

    def verify(self, question: str, sentences: list[dict[str, Any]], sources: list[dict[str, str]]) -> dict[str, Any]:
        """Label sentences written anywhere against the sources given. Stored documents are never read."""
        from .rag.components.contracts import AnswerSentence, Evidence
        everything = tuple(item["source_id"] for item in sources)
        evidence = [Evidence(item["source_id"], "", "", item.get("title") or item["source_id"], "given",
                             item["text"], "given", 1.0) for item in sources]
        asked = [AnswerSentence(item["text"], tuple(item.get("source_ids") or everything)) for item in sentences]
        labelled, complete = self.application.answers.verify(asked, evidence, question)
        return {"sentences": [{"text": item.text, "source_ids": list(item.citation_ids), "support": item.support.value}
                              for item in labelled], "check": "complete" if complete else "incomplete"}

    def ask(self, question: str, *, access: Access, cancel_event: threading.Event | None = None,
            engine_id: str = "graph", document_ids: tuple[str, ...] = (),
            remove_unsupported: bool = False, use_graph: bool = True, progress: Any = None,
            caller: str = "") -> dict[str, Any]:
        if not question.strip():
            raise ValueError("Ask a question")
        context = self._context(engine_id, document_ids, access, use_graph)
        started = time.perf_counter()
        checked = self.application.answers.checks_answers() if self.cache is not None else None
        key = self._cache_key(question, context, remove_unsupported, checked) if self.cache is not None else ""
        if key and (remembered := self._remembered(key, access)) is not None:
            if self.metrics is not None:
                self.metrics.remembered_answer(remembered)
            self._count(caller, remembered, remembered=1)
            return remembered
        options = {"remove_unsupported": True} if remove_unsupported else {}
        if progress is not None:
            options["progress"] = progress  # Told each stage as it begins: search, ranking, facts, answer, check.
        if key:
            options["check_answer"] = checked  # As its name says, even if the switch is turned meanwhile.
        try:
            result = self.application.answers.query(question, cancel_event=cancel_event, context=context, **options)
            if result.outcome is Outcome.ERROR:
                raise ReaderQueryError(str(result.verification.get("error_code", "query_failed")))
        except RagDevError as exc:
            cancelled = exc.code == QueryCancelledError.code
            if not cancelled:  # Tells the operator why, and nothing about the question.
                log.warning("A question could not be answered (%s)", exc.code)
            if self.metrics is not None:
                self.metrics.failed(cancelled=cancelled)
            if not cancelled:
                self._count(caller, failed=1)
            raise
        answer = result.as_dict()
        self._quote(answer)
        if self.metrics is not None:
            self.metrics.answered(answer, time.perf_counter() - started)
        self._count(caller, answer, timed=1, seconds=round(time.perf_counter() - started, 3),
                    tokens=sum(answer["verification"].get("tokens", {}).values()))
        # An answer whose check or search was incomplete, or which failed its check, may do better next time.
        if (key and answer["verification"].get("sentence_check", "off") in {"complete", "off"}
                and not answer["verification"].get("unsupported_sentences")
                and not answer["verification"].get("degraded")):
            self.cache.put(key, answer)
            try:  # A document may have gone, and the memory been cleared, just before that.
                self.validate_result(answer, access=access)
            except RagDevError:
                self.cache.drop(key)
                raise
        return answer

    def _count(self, caller: str, answer: dict[str, Any] | None = None, **counts: float) -> None:
        """For the Admin page. An answer is never lost because it could not be counted."""
        if answer is not None and answer["outcome"] == Outcome.INSUFFICIENT_EVIDENCE.value:
            counts["unanswered"] = 1
        try:
            self.application.metadata.note_question(caller, **counts)
        except Exception as exc:
            log.warning("A question could not be counted (%s)", type(exc).__name__)

    def _quote(self, answer: dict[str, Any]) -> None:
        """Add the exact words each sentence rests on, and their line where the original is plain text."""
        sources = {item["citation_id"]: item for item in answer["citations"]}
        originals: dict[str, str | None] = {}

        def line(item: dict[str, Any], words: str) -> int | None:
            version = item["version_id"]
            if version not in originals:
                originals[version] = self._plain_original(item["document_id"], version)
            return line_of(words, originals[version]) if originals[version] else None

        for sentence in answer["sentences"]:
            found = []
            for name in sentence["citation_ids"]:
                for words in quotes(sentence["text"], sources[name]["excerpt"]) if name in sources else ():
                    number = line(sources[name], words)
                    found.append({"citation_id": name, "text": words, **({"line": number} if number else {})})
            sentence["quotes"] = found

    def _plain_original(self, document_id: str, version_id: str) -> str | None:
        try:
            _, version = self.sources.active(document_id, version_id)
            if (not version.private_file_ref.casefold().endswith((".txt", ".md", ".markdown"))
                    or not 0 < version.source_size <= 2_000_000):
                return None
            return self.sources.snapshot(document_id, version_id).content.decode("utf-8-sig")
        except (RagDevError, UnicodeDecodeError, AttributeError):
            return None  # Only the line number is lost.

    def _cache_key(self, question: str, context: QueryContext, remove_unsupported: bool, checked: bool) -> str:
        """Everything that could change the answer, so that nothing else can share its name."""
        scope = context.collection_ids
        indexes = self.application.indexes.current(context.engine_id, collection_ids=scope)
        parts = [question.strip(), context.engine_id, sorted(context.document_ids),
                 None if scope is None else sorted(scope), remove_unsupported, context.use_graph,
                 checked, self._configuration,
                 [[item.source_version_id, item.index_id] for item in indexes]]
        return hashlib.sha256(json.dumps(parts).encode()).hexdigest()

    def _remembered(self, key: str, access: Access) -> dict[str, Any] | None:
        started = time.perf_counter()
        answer = self.cache.get(key)
        try:
            if answer is None:
                return None
            self.validate_result(answer, access=access)
            earlier = {name: value for name, value in answer["verification"].items() if name not in {"stages_ms", "tokens"}}
            return {**answer, "request_id": str(uuid.uuid4()), "verification": {
                **earlier, "cached": True, "provider_calls": 0,
                "duration_ms": round((time.perf_counter() - started) * 1000, 3)}}
        except (RagDevError, KeyError, TypeError):
            return None

    def validate_result(self, result: dict[str, Any], *, access: Access) -> None:
        """Run again after asynchronous authorization checks, before delivery."""
        versions = {item["version_id"] for item in result.get("results", [])}
        versions.update(item["version_id"] for item in result.get("citations", []))
        if "version_id" in result:
            versions.add(result["version_id"])
        versions.update(item["version_id"] for item in result.get("documents", []))
        # A source found through other files' facts shows those facts too.
        versions.update(step["version_id"] for item in (*result.get("results", []), *result.get("citations", []))
                        for step in item.get("connections", []))
        self.sources.assert_current(versions)
        self.sources.assert_readable(versions, access.readable)

    def catalog(self, *, access: Access) -> dict[str, Any]:
        from .rag.registry import ENGINE_CATALOG
        application = self.application
        configured = set(application.settings.enabled_engines)
        backends = application.router.retrievers
        recipes = {}
        availability = {}
        runtime = application.engine_readiness()
        for spec in ENGINE_CATALOG:
            backend = backends.get(spec.engine_id)
            if (spec.engine_id not in configured or backend is None
                    or not runtime.get(spec.engine_id) or not all(item.available for item in runtime[spec.engine_id])):
                availability[spec.engine_id] = False
                continue
            try:
                recipes[spec.engine_id] = backend.recipe() if hasattr(backend, "recipe") else None
                availability[spec.engine_id] = True
            except Exception:
                availability[spec.engine_id] = False
        heads = {spec.engine_id: {index.source_version_id: index for index in application.indexes.current(spec.engine_id)}
                 for spec in ENGINE_CATALOG}
        documents = []
        for document in application.metadata.list_documents():
            if (document.deleted_at is not None or document.active_version_id is None
                    or not access.can_read(document.collection_id)):
                continue
            states, pending = {}, None
            for spec in ENGINE_CATALOG:
                supported = spec.engine_id == "graph" or document.media_type == "application/pdf"
                index = heads[spec.engine_id].get(document.active_version_id)
                recipe = recipes.get(spec.engine_id)
                ready = bool(supported and availability[spec.engine_id] and index is not None
                             and (recipe is None or index.recipe == recipe))
                state = ("unconfigured" if spec.engine_id not in configured else "unsupported" if not supported
                         else "unavailable" if not availability[spec.engine_id] else "ready" if ready
                         else "needs_reindex" if index is not None else "not_indexed")
                if state == "not_indexed":
                    if pending is None:  # Looked up only for the few that are not ready.
                        pending = application.indexes.for_document(document.document_id)
                    matching = [item for item in pending if item.source_version_id == document.active_version_id
                                and item.recipe.engine_id == spec.engine_id
                                and (recipe is None or item.recipe == recipe)]
                    if matching:
                        state = {"staged": "queued", "building": "building", "failed": "failed"}.get(
                            matching[-1].status.value, state)
                states[spec.engine_id] = {"state": state, "ready": ready}
            documents.append({"document_id": document.document_id, "version_id": document.active_version_id,
                              "display_name": document.display_name, "media_type": document.media_type,
                              "engines": states})
        # Files with the same name are told apart by where they belong.
        places = application.metadata.repeated_names(access.readable)
        for item in documents:
            if place := places.get(item["document_id"]):
                item["collection"] = place
        result = {"engines": [{"engine_id": spec.engine_id, "display_name": spec.display_name,
                    "implemented": spec.implemented, "configured": spec.engine_id in configured,
                    "available": availability[spec.engine_id],
                    "max_documents": 16 if spec.engine_id == "graph" else 1,
                    "requires_document": spec.engine_id != "graph"} for spec in ENGINE_CATALOG],
                  "documents": documents, "connected_facts": self._has_facts(),
                  "max_question_chars": application.settings.max_question_chars}
        self.validate_result(result, access=access)
        return result

    def _has_facts(self) -> bool:
        """Whether following connected facts can add anything: some were read, or are being read."""
        facts = self.application.facts
        return facts is not None and bool((facts.model is not None and facts.reading()) or facts.progress()["facts"])

    def fetch_asset(self, document_id: str, *, access: Access, version_id: str | None = None,
                    page_number: int | None = None) -> dict[str, Any]:
        document, version = self._readable(document_id, version_id, access)
        if page_number is None:
            content = self.sources.snapshot(document_id, version.version_id).content
            media_type, attachment = "application/octet-stream", True
        else:
            if (type(page_number) is not int or not 1 <= page_number <= self.application.settings.max_pdf_pages
                    or document.media_type != "application/pdf"):
                raise ValueError("Select an original PDF page within the supported limit")
            name = f"page-{page_number}.png"
            from .rag.components.pdf_pages import rasterize_pdf
            snapshot = self.sources.snapshot(document_id, version.version_id)
            content = rasterize_pdf(snapshot.content, self.application.settings.staging_dir,
                self.application.inference, max_pages=self.application.settings.max_pdf_pages,
                page_numbers=(page_number,))[name]
            media_type, attachment = "image/png", False
        self.sources.assert_current((version.version_id,))
        return {"document_id": document_id, "version_id": version.version_id,
                "display_name": document.display_name, "media_type": media_type,
                "attachment": attachment, "content": content}

    def fetch_document(
        self,
        document_id: str,
        *,
        access: Access,
        version_id: str | None = None,
        max_chars: int | None = None,
        passage: str | None = None,
    ) -> dict[str, Any]:
        """The text of a document from its start, or from just before a passage that an answer cited."""
        document, version = self._readable(document_id, version_id, access)
        selected_version = version.version_id
        requested_limit = self.max_fetch_chars if max_chars is None else max_chars
        if requested_limit < 1 or requested_limit > self.max_fetch_chars:
            raise ValueError(f"max_chars must be between 1 and {self.max_fetch_chars}")
        sections: list[str] = []
        used = 0
        truncated = False
        first = max(0, self._place(document_id, selected_version, passage) - 1) if passage else 0
        with closing(self.application.metadata.iter_chunks_for_version(selected_version)) as chunks:
            for chunk in chunks:
                if chunk.ordinal < first:
                    continue
                section = f"[{chunk.locator}]\n{chunk.text.strip()}"
                separator = 2 if sections else 0
                remaining = requested_limit - used - separator
                if remaining <= 0:
                    truncated = True
                    break
                if len(section) > remaining:
                    sections.append(section[:remaining])
                    used += remaining + separator
                    truncated = True
                    break
                sections.append(section)
                used += len(section) + separator
        self.sources.assert_current((selected_version,))
        return {
            "document_id": document.document_id,
            "version_id": selected_version,
            "display_name": document.display_name,
            "media_type": document.media_type,
            "text": "\n\n".join(sections),
            "truncated": truncated,
            **({"starts_later": True} if first else {}),
        }

    def _place(self, document_id: str, version_id: str, passage: str) -> int:
        """Where a cited passage stands in its document."""
        index = self.application.indexes.ready(document_id, "graph")
        if index is not None and index.source_version_id == version_id:
            if index.artifact_ref is None:  # The legacy search keeps no list of its passages.
                return 0
            for place, item in enumerate(self.application.artifacts.passages(index)):
                if item["unit_id"] == passage:
                    return place
        raise DocumentNotFoundError("Passage is unavailable")
