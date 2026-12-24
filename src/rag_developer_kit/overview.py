"""What an administrator can see about an installation. Never a key, a question or document text."""
from __future__ import annotations

import json
import os
import sys
import time
from typing import Any
from urllib.parse import urlparse
import uuid

from .config import Settings
from .errors import RagDevError
from .http_client import HttpClientError
from .metadata import utc_now
from .rag.components.contracts import Chunk, Evidence

HERE = "this computer"
PEOPLE_FILE = "people.json"
MOST_FAILURES = 20
USE_DAYS = 30
JOBS = {"answers": "writing answers", "search": "searching", "ranking": "ranking", "facts": "connecting facts",
        "checks": "checking answers"}
SAMPLE = "Asha Rao manages the harbour office in Leeds."


def models_in_use(settings: Settings) -> list[dict[str, str]]:
    """Which model does each job, and whose computer it runs on."""
    def entry(use: str, provider: str, model: str, address: str) -> dict[str, str]:
        host = urlparse(address).hostname or ""
        where = {"bedrock": f"Amazon Bedrock, {settings.bedrock_region}", "local": HERE,
                 "nvidia": "integrate.api.nvidia.com"}.get(provider, host)
        return {"use": use, "model": model, "where": HERE if where in {"127.0.0.1", "localhost", "::1"} else where}

    found = []
    if settings.answer_provider != "extractive":
        found.append(entry("answers", settings.answer_provider, settings.answer_model,
                           {"openai": settings.openai_base_url}.get(settings.answer_provider, settings.ollama_base_url)))
    if "graph" in settings.enabled_engines and settings.embedding_provider != "hash":
        own = settings.embedding_provider == "ollama" or settings.embedding_api_key
        found.append(entry("search", settings.embedding_provider, settings.embedding_model,
                           settings.embedding_base_url if own else settings.openai_base_url))
    if settings.retrieval_profile == "hybrid" and settings.reranker_provider != "none":
        local = settings.reranker_provider == "local"
        found.append(entry("ranking", settings.reranker_provider,
                           "bge-reranker-v2-m3" if local else settings.reranker_model, settings.reranker_base_url))
    if settings.graph_search and settings.facts_provider == "ollama":
        found.append(entry("facts", "ollama", settings.answer_model, settings.ollama_base_url))
    elif settings.graph_search and settings.facts_api_key:
        found.append(entry("facts", "openai", settings.facts_model, settings.facts_base_url))
    if settings.answer_check and settings.check_model:
        found.append(entry("checks", "openai", settings.check_model, settings.check_base_url))
    return found


def check_models(app: Any) -> list[dict[str, Any]]:
    """Ask each model one small question, so that a wrong key, name or address shows at once."""
    def ranking() -> None:
        # Its usual method hides a failure, because a question can be answered without it.
        getattr(app.hybrid.reranker, "ask", app.hybrid.reranker.score)("Who manages it?", [SAMPLE, "Something else."])

    tests = {
        "answers": lambda: app.answers.provider.answer("Who manages the harbour office?", [
            Evidence("c1", "check", "check", "check.txt", "line 1", SAMPLE, "check", 1.0)]),
        "search": lambda: app.embedding.embed(SAMPLE),
        "ranking": ranking,
        "checks": lambda: app.answers.checker.check([(SAMPLE, [SAMPLE])], "Who manages the harbour office?"),
        "facts": lambda: app.facts.model.facts(Chunk("check", "check", "check", 0, SAMPLE, "line 1", 0, 0), "check.txt"),
    }
    results = []
    for entry in models_in_use(app.settings):
        problem = code = ""
        print(f"Checking {JOBS.get(entry['use'], entry['use'])}: {entry['model']}...", end="", file=sys.stderr, flush=True)
        started = time.monotonic()
        try:
            tests[entry["use"]]()
        except (RagDevError, HttpClientError) as exc:
            code = getattr(exc, "code", "provider_unavailable")
            cause = exc.__cause__ if isinstance(exc.__cause__, HttpClientError) else ""
            problem = f"{exc}" + (f": {cause}" if cause and str(cause) not in str(exc) else "")
            if reason := getattr(cause or exc, "reason", ""):
                problem += f". The provider said: {reason}"
            if getattr(cause, "status", None) == 429:
                problem += (". If waiting does not help, your account may not be allowed this model at all. Compare its limits "
                            "with openai_requests_per_minute in reader.toml, or choose another model")
        except (KeyError, TypeError, ValueError, ArithmeticError):
            problem, code = "It answered in a form that is not understood", "invalid_provider_response"
        app.metadata.note_model(entry["use"], entry["model"], code)
        print(f" {'failed' if problem else 'works'} after {time.monotonic() - started:.1f} s", file=sys.stderr, flush=True)
        results.append({**entry, "works": not problem, "problem": problem})
    return results


def remember_people(settings: Settings, accounts: list[dict[str, Any]], apps: list[dict[str, Any]]) -> None:
    """Save who may sign in, for the Admin page.

    Only host commands may ask Keycloak. Saving their answer keeps it that way: the web
    server needs no right to look, let alone to change anything.
    """
    people = {
        "as_of": utc_now(),
        "accounts": [{"email": item["email"], "role": item["role"],
                      "active": item["enabled"] and item["status"] == "active"} for item in accounts],
        "apps": [{"name": item["client_id"].removeprefix("app-"), "active": item["enabled"]} for item in apps],
    }
    path = settings.data_dir / PEOPLE_FILE
    draft = path.with_name(f".{uuid.uuid4().hex}.tmp")
    try:
        descriptor = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(people, stream)
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)


def known_people(settings: Settings) -> dict[str, Any] | None:
    try:
        found = json.loads((settings.data_dir / PEOPLE_FILE).read_text(encoding="utf-8"))
        return {key: found[key] for key in ("as_of", "accounts", "apps")}
    except (OSError, KeyError, TypeError, ValueError):
        return None


def overview(app: Any, documents: list[dict[str, Any]]) -> dict[str, Any]:
    """Everything on the Admin page. The caller must already be known to be an administrator."""
    services = [*app._storage_readiness(), app.answers.provider.readiness()]
    works = {item.name: item.available for item in services if item.detail != "off"}
    models = [{**item, "last": app.metadata.model_note(item["use"], item["model"])} for item in models_in_use(app.settings)]
    failing = {item["use"] for item in models if item["last"] and item["last"]["code"]}
    for name in works:  # A saved key proves nothing, so a failed last use outweighs it.
        use = ("answers" if name == "answer-provider" else "search" if name.endswith("embedding")
               else "ranking" if name.endswith("reranker") else "")
        works[name] = works[name] and use not in failing
    works["worker"] = app.worker_runs()
    if app.redis is not None:
        works["redis"] = app.redis_answers()
    if app.settings.embedding_provider == "hash":  # No model, but how files are found must not be left out.
        models.insert(1 if models and models[0]["use"] == "answers" else 0,
                      {"use": "search", "model": "", "where": HERE, "last": None})
    states = [item["status"] for item in documents]
    facts = None
    if app.facts is not None:
        configured = app.facts.model is not None
        facts = {"on": configured and app.metadata.reading_facts(), "configured": configured, **app.facts.progress()}
    return {
        "services": [{"name": name, "works": available} for name, available in works.items()],
        "models": [{**item, "last": {key: item["last"][key] for key in ("code", "since")} if item["last"] else None}
                   for item in models],
        "files": {state: states.count(state) for state in ("ready", "processing", "failed")},
        "failures": [{"name": item["name"], "error_code": item["error_code"]}
                     for item in documents if item["status"] == "failed"][:MOST_FAILURES],
        "facts": facts,
        "checks": {"on": app.answers.checks_answers(), "configured": app.settings.answer_check},
        "people": known_people(app.settings),
        "use": {"days": USE_DAYS, "callers": [
            {"app": item["caller"], "asked": item["asked"], "unanswered": item["unanswered"], "failed": item["failed"],
             "remembered": item["remembered"], "tokens": item["tokens"],
             "seconds": round(item["seconds"] / item["timed"], 1) if item["timed"] else None}
            for item in app.metadata.questions_asked(USE_DAYS)]},
    }
