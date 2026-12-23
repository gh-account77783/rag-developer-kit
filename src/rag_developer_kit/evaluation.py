"""Measure answers to your own questions: what was found, what was right, and what it cost."""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
import csv
from dataclasses import dataclass
from datetime import UTC, datetime
import io
import re
import statistics
from typing import Any

from . import __version__
from .errors import EvaluationError, RagDevError
from .rag.components.contracts import Evidence, Outcome, QueryContext
from .rag.components.observation import observing

MOST_QUESTIONS = 5000
UNKNOWN = "don't know"
CORRECT, WRONG, ERROR, UNJUDGED = "correct", "wrong", "error", "not judged"
# What may explain a difference between two reports.
SETUP = ("answer_provider", "answer_model", "answer_mode", "answer_instructions", "answer_check", "check_model",
         "answer_max_context_chars", "facts_provider", "facts_model", "facts_instructions", "graph_search",
         "embedding_provider", "embedding_model_id", "embedding_dimension", "reranker_provider", "reranker_model",
         "retrieval_profile", "retrieval_seed_limit", "retrieval_graph_limit", "retrieval_graph_scope",
         "retrieval_max_evidence", "retrieval_min_vector_score", "chunk_size", "chunk_overlap", "file_readers",
         "text_splitter", "csv_delimiter")


FEW_PASSAGES = 0.5  # From this share of a library on, finding a passage says little.


@dataclass(frozen=True, slots=True)
class Question:
    text: str
    expected: str = ""
    sources: tuple[tuple[str, str], ...] = ()  # File names, each with a place in it or "".


def _plain(text: str) -> str:
    return re.sub(r"\W+", " ", text.replace("’", "'").casefold()).strip()


def _parts(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").split(";") if part.strip()]


def read_questions(raw: bytes) -> list[Question]:
    """A CSV file with the columns question, answer, files and place, of which only the first is always needed."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise EvaluationError("Save the questions as CSV in UTF-8") from exc
    first = text.partition("\n")[0]
    try:
        rows = csv.DictReader(io.StringIO(text, newline=""), delimiter=";" if first.count(";") > first.count(",") else ",",
                              strict=True)
        rows.fieldnames = [(name or "").strip().casefold() for name in rows.fieldnames or ()]
        if "question" not in rows.fieldnames or not {"answer", "files"} & set(rows.fieldnames):
            raise EvaluationError("The first line must name the columns: question, and answer or files, or both")
        questions = []
        for row in rows:
            asked = (row.get("question") or "").strip()
            if not asked:
                continue
            files, places = _parts(row.get("files")), _parts(row.get("place"))
            if places and len(places) not in {1, len(files)}:
                raise EvaluationError(f"Line {rows.line_num}: give one place, or one for each file")
            places = places * len(files) if len(places) == 1 else places or [""] * len(files)
            questions.append(Question(asked, (row.get("answer") or "").strip(), tuple(zip(files, places))))
    except csv.Error as exc:
        raise EvaluationError(f"The questions are not valid CSV: {exc}") from exc
    if not 0 < len(questions) <= MOST_QUESTIONS:
        raise EvaluationError(f"Give between 1 and {MOST_QUESTIONS} questions")
    return questions


def _holds(evidence: Sequence[Evidence], name: str, place: str) -> bool:
    exact = re.compile(rf"(?<!\w){re.escape(place)}(?!\w)", re.IGNORECASE)
    return any(item.display_name.casefold() == name.casefold() and (not place or exact.search(item.locator))
               for item in evidence)


class QuestionTest:
    """Asks each question as a user would, then judges the search and the answer separately."""

    def __init__(self, app: Any, *, collection: str | None = None, search_only: bool = False) -> None:
        self.app, self.search_only = app, search_only
        self.context = QueryContext(collection_ids=frozenset({collection}) if collection else None)
        self.judge = getattr(app.answers.checker or app.answers.provider, "same_answer", None)

    def searched(self) -> dict[str, Any]:
        """The libraries that the questions go to, and how much they hold."""
        metadata, scope = self.app.metadata, self.context.collection_ids
        files, passages, names = Counter(), Counter(), set()
        for index in self.app.indexes.current("graph", collection_ids=scope):
            version = metadata.version(index.source_version_id)
            document = metadata.document(version.document_id)
            files[document.collection_id] += 1
            passages[document.collection_id] += version.expected_chunk_count
            names.add(document.display_name)
        return {"collections": [{"collection_id": item["collection_id"], "name": item["name"],
                                 "files": files[item["collection_id"]]}
                                for item in metadata.visible_collections(scope) if files[item["collection_id"]]],
                "files": files.total(), "passages": passages.total(), "names": names}

    def calls(self, questions: Sequence[Question]) -> int:
        """About how many requests to the answering and checking models. A second search or a retry adds more."""
        if self.search_only:
            return 0
        judged = sum(bool(item.expected) and _plain(item.expected) != _plain(UNKNOWN) for item in questions)
        answers = self.app.answers
        checked = answers.checks_answers() and hasattr(answers.checker or answers.provider, "check")
        return len(questions) * (2 if checked else 1) + (judged if self.judge else 0)

    def _verdict(self, question: Question, outcome: Outcome, answer: str) -> str:
        if outcome is Outcome.ERROR:
            return ERROR
        gave_up = outcome is Outcome.INSUFFICIENT_EVIDENCE
        if not question.expected:
            return UNJUDGED
        if _plain(question.expected) == _plain(UNKNOWN):
            return CORRECT if gave_up else WRONG
        if gave_up:
            return UNKNOWN
        if _plain(question.expected) == _plain(answer):
            return CORRECT
        if self.judge is None:
            return UNJUDGED
        try:
            return CORRECT if self.judge(question.text, question.expected, answer) else WRONG
        except RagDevError:
            return UNJUDGED

    def ask(self, question: Question) -> dict[str, Any]:
        row: dict[str, Any] = {"question": question.text, "expected": question.expected}
        if self.search_only:
            with observing() as seen:
                evidence, made = self.app.answers.search(question.text, context=self.context), seen.report()
            made["duration_ms"] = round(sum(made["stages_ms"].values()), 1)
        else:
            result, evidence = self.app.answers.query_with_evidence(question.text, context=self.context)
            made = dict(result.verification)
            with observing() as seen:
                row["verdict"] = self._verdict(question, result.outcome, result.answer)
            row |= {"answer": result.answer, "judging_calls": seen.model_calls,
                    "sentences": [{"text": item.text, "support": item.support.value} for item in result.sentences],
                    "cited": [f"{item.display_name}, {item.locator}" for item in result.citations]}
        if question.sources:
            missing = [", ".join(filter(None, source)) for source in question.sources if not _holds(evidence, *source)]
            row |= {"found": not missing, "missing": missing}
        return row | {"passages": [f"{item.display_name}, {item.locator}" for item in evidence], "made": made}

    def run(self, questions: Sequence[Question], progress: Callable[[int, dict[str, Any]], None]) -> dict[str, Any]:
        rows, failures = [], 0
        for number, question in enumerate(questions, 1):
            rows.append(row := self.ask(question))
            progress(number, row)
            failures = failures + 1 if row.get("verdict") == ERROR else 0
            if failures == 5:
                raise EvaluationError(f"Stopped after five failures in a row: {row['made'].get('error_code', 'unknown')}")
        setup, searched = self.app.settings.diagnostics(), self.searched()
        del searched["names"]
        return {"version": __version__, "made_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "setup": {name: setup[name] for name in SETUP if name in setup},
                "searched": searched, "summary": summary(rows), "questions": rows}


def summary(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    searched = [row for row in rows if "found" in row]
    verdicts = Counter(row["verdict"] for row in rows if "verdict" in row)
    both = [row for row in searched if row.get("verdict") in {CORRECT, WRONG, UNKNOWN}]
    seconds = [row["made"].get("duration_ms", 0) / 1000 for row in rows]
    return {
        "questions": len(rows),
        "found": {"yes": sum(row["found"] for row in searched), "of": len(searched)},
        "answers": {name: verdicts[name] for name in (CORRECT, WRONG, UNKNOWN, UNJUDGED, ERROR)},
        "found_and_correct": {"yes": sum(row["found"] and row["verdict"] == CORRECT for row in both), "of": len(both)},
        "unsupported_sentences": sum(item["support"] == "unsupported" for row in rows for item in row.get("sentences", ())),
        "median_seconds": round(statistics.median(seconds), 2), "slowest_seconds": round(max(seconds), 2),
        "model_calls": sum(row["made"].get("provider_calls", 0) for row in rows),
        "judging_calls": sum(row.get("judging_calls", 0) for row in rows),
        "tokens": sum(sum(row["made"].get("tokens", {}).values()) for row in rows),
    }


def _share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({100 * part / whole:.0f}%)" if whole else "none to judge"


def _lines(found: dict[str, Any]) -> list[tuple[str, str]]:
    answers = found["answers"]
    judged = answers[CORRECT] + answers[WRONG] + answers[UNKNOWN]
    return [("Evidence found", _share(found["found"]["yes"], found["found"]["of"])),
            ("Answers correct", _share(answers[CORRECT], judged)),
            ("  wrong", str(answers[WRONG])), ("  don't know", str(answers[UNKNOWN])),
            ("  not judged or failed", str(answers[UNJUDGED] + answers[ERROR])),
            ("Found and correct", _share(found["found_and_correct"]["yes"], found["found_and_correct"]["of"])),
            ("Unsupported sentences", str(found["unsupported_sentences"])),
            ("Seconds, usual and slowest", f"{found['median_seconds']} and {found['slowest_seconds']}"),
            ("Model calls, answering and judging", f"{found['model_calls']} and {found['judging_calls']}"),
            ("Tokens, where counted", str(found["tokens"]))]


def absent(questions: Sequence[Question], names: set[str]) -> list[str]:
    """Files that the questions name and the library does not have, as a search can never find them."""
    known = {name.casefold() for name in names}
    return sorted({name for question in questions for name, _ in question.sources if name.casefold() not in known})


def _remarks(report: dict[str, Any]) -> list[str]:
    """What the numbers cannot show."""
    whole = report.get("searched", {}).get("passages", 0)
    given = statistics.median(len(row["passages"]) for row in report["questions"])
    if not report["summary"]["found"]["of"] or given < FEW_PASSAGES * whole or not whole:
        return []
    return [f"The model was given about {given:.0f} of the {whole} passages, so most of the library. "
            '"Evidence found" says little about the search until there are more files.']


def describe(report: dict[str, Any], before: dict[str, Any] | None = None) -> str:
    """The report in plain text, beside an earlier one if given."""
    lines = _lines(report["summary"])
    if before is None:
        return "\n".join([*(f"{name:<36}{value}" for name, value in lines), *_remarks(report)])
    try:
        text = [f"{'':<36}{'before':<22}now"]
        text += [f"{name:<36}{old:<22}{new}" for (name, new), (_, old) in zip(lines, _lines(before["summary"]))]
        text += [f"Setting {name}: {before['setup'].get(name)!r} before, {value!r} now"
                 for name, value in report["setup"].items() if before["setup"].get(name) != value]
        earlier = {row["question"]: row for row in before["questions"]}
        for name, state in (("found", lambda row: row.get("found")),
                            ("correct", lambda row: {CORRECT: True, WRONG: False, UNKNOWN: False}.get(row.get("verdict")))):
            pairs = [(row["question"], state(earlier[row["question"]]), state(row))
                     for row in report["questions"] if row["question"] in earlier]
            for title, wanted in ((f"Now {name}", (False, True)), (f"No longer {name}", (True, False))):
                changed = [question for question, old, new in pairs if (old, new) == wanted]
                if changed:
                    text += [f"{title}:", *(f"  {question}" for question in changed)]
    except (AttributeError, KeyError, TypeError) as exc:
        raise EvaluationError("The earlier report was not made by this command") from exc
    return "\n".join([*text, *_remarks(report)])
