"""Operating figures for Prometheus. Served on this computer only, and without anyone's data."""
from __future__ import annotations

from collections import Counter as Tally
from collections.abc import Callable
import logging
from typing import Any

from prometheus_client import CollectorRegistry, Counter, Histogram, generate_latest, start_http_server
from prometheus_client.core import GaugeMetricFamily

from .access import HOST_ACCESS
from .rag.components.contracts import Support

log = logging.getLogger(__name__)
STATUSES = ("ready", "processing", "failed")


# Why a request did not succeed, in the words of the chart.
FAILURES = ("not valid or not found", "not signed in", "not allowed", "too many requests", "failed here",
            "file refused")

STAGES = ("search", "ranking", "facts", "answer", "check")


def _failure(route: str, method: str, status: int) -> str:
    """The kind of failure, or nothing for a request that went well."""
    if status < 400 or status == 499:  # Nobody waited for it any more.
        return ""
    if status >= 500:
        return FAILURES[4]
    if status in {413, 415, 422} and (route == "/api/upload" or (route, method) == ("/v1/documents", "POST")):
        return FAILURES[5]
    return {401: FAILURES[1], 403: FAILURES[2], 429: FAILURES[3]}.get(status, FAILURES[0])


class _State:
    """Asked at each reading: does this part work now?"""

    def __init__(self, parts: dict[str, Callable[[], bool]]) -> None:
        self.parts = parts

    def describe(self):
        return []

    def collect(self):
        family = GaugeMetricFamily("ragdev_part_works", "1 while a part of the installation works", labels=["part"])
        for part, works in self.parts.items():
            try:
                family.add_metric([part], float(works()))
            except Exception as exc:  # A figure must never take the others down.
                log.warning("The state of %s could not be read (%s)", part, type(exc).__name__)
        yield family


class _Documents:
    """Counted when asked, so the figure is never stale."""

    def __init__(self, library: Any) -> None:
        self.library = library

    def describe(self):
        return []

    def collect(self):
        try:
            counts = Tally(item["status"] for item in self.library.documents(HOST_ACCESS))
        except Exception as exc:  # A figure must never take the others down.
            log.warning("Documents could not be counted (%s)", type(exc).__name__)
            return
        family = GaugeMetricFamily("ragdev_documents", "Documents by status", labels=["status"])
        for status in STATUSES:
            family.add_metric([status], counts[status])
        yield family


class Metrics:
    def __init__(self, library: Any = None, parts: dict[str, Callable[[], bool]] | None = None) -> None:
        self.registry = registry = CollectorRegistry()
        self.requests = Counter("ragdev_requests", "Requests by route and result",
                                ["route", "method", "status"], registry=registry)
        self.failures = Counter("ragdev_failed_requests", "Requests that did not succeed, by kind", ["kind"], registry=registry)
        self.answers = Counter("ragdev_answers", "Questions by result", ["outcome"], registry=registry)
        self.remembered = Counter("ragdev_answers_remembered", "Questions answered from memory", registry=registry)
        self.seconds = Histogram("ragdev_answer_seconds", "Time to answer a new question", registry=registry,
                                 buckets=(1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 90, 120, 180, 300))
        self.stages = Histogram("ragdev_stage_seconds", "Time in each stage of a new answer", ["stage"], registry=registry,
                                buckets=(.05, .1, .25, .5, 1, 2, 5, 10, 20, 30, 60, 120, 300))
        self.tokens = Counter("ragdev_model_tokens", "Tokens model services counted for answers", ["direction"],
                              registry=registry)
        self.sentences = Counter("ragdev_sentences", "Answer sentences by check result", ["support"],
                                 registry=registry)
        # Start at zero, so that a chart does not miss the first one after a restart.
        for outcome in ("answer", "insufficient_evidence", "error", "cancelled"):
            self.answers.labels(outcome)
        for kind in FAILURES:
            self.failures.labels(kind)
        for stage in STAGES:
            self.stages.labels(stage)
        for direction in ("input", "output"):
            self.tokens.labels(direction)
        for support in Support:
            self.sentences.labels(support.value)
        if library is not None:
            registry.register(_Documents(library))
        if parts:
            registry.register(_State(parts))

    def requested(self, route: str, method: str, status: int) -> None:
        self.requests.labels(route, method, status).inc()
        if kind := _failure(route, method, status):
            self.failures.labels(kind).inc()

    def answered(self, result: dict[str, Any], seconds: float) -> None:
        self.answers.labels(result["outcome"]).inc()
        self.seconds.observe(seconds)
        made = result.get("verification", {})
        for stage, spent in made.get("stages_ms", {}).items():
            self.stages.labels(stage).observe(spent / 1000)
        for direction, count in made.get("tokens", {}).items():
            self.tokens.labels(direction).inc(count)
        for sentence in result["sentences"]:
            self.sentences.labels(sentence["support"]).inc()

    def remembered_answer(self, result: dict[str, Any]) -> None:
        self.answers.labels(result["outcome"]).inc()
        self.remembered.inc()

    def failed(self, *, cancelled: bool = False) -> None:
        self.answers.labels("cancelled" if cancelled else "error").inc()

    def text(self) -> str:
        return generate_latest(self.registry).decode()

    def serve(self, port: int) -> Callable[[], None]:
        """Answer Prometheus on this computer; returns a function that stops."""
        server, thread = start_http_server(port, "127.0.0.1", self.registry)

        def stop() -> None:
            server.shutdown()
            server.server_close()
            thread.join()
        return stop
