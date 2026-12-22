"""What happened while one question was worked on, kept apart from every other question."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import time


@dataclass(slots=True)
class Observation:
    model_calls: int = 0
    degraded: set[str] = field(default_factory=set)  # Parts of the search that were unavailable.
    seconds: dict[str, float] = field(default_factory=dict)  # Spent in each stage, not counting stages inside it.
    input_tokens: int = 0  # As far as the model services say.
    output_tokens: int = 0
    progress: Callable[[str], None] | None = None  # Told which stage begins.
    _open: list[tuple[str, float]] = field(default_factory=list)

    def report(self) -> dict[str, object]:
        """What an answer says about its own making."""
        found: dict[str, object] = {
            "provider_calls": self.model_calls,
            "stages_ms": {name: round(1000 * spent, 1) for name, spent in self.seconds.items()}}
        if self.input_tokens or self.output_tokens:
            found["tokens"] = {"input": self.input_tokens, "output": self.output_tokens}
        if self.degraded:
            found["degraded"] = sorted(self.degraded)
        return found


_current: ContextVar[Observation | None] = ContextVar("ragdev_observation", default=None)


@contextmanager
def observing(progress: Callable[[str], None] | None = None) -> Iterator[Observation]:
    seen = Observation(progress=progress)
    token = _current.set(seen)
    try:
        yield seen
    finally:
        _current.reset(token)


def note_model_call() -> None:
    if (seen := _current.get()) is not None:
        seen.model_calls += 1


def note_degraded(part: str) -> None:
    """A part of the search did not work, so the same question may be answered better later."""
    if (seen := _current.get()) is not None:
        seen.degraded.add(part)


@contextmanager
def stage(name: str) -> Iterator[None]:
    """Time one stage of the work: search, ranking, facts, answer or check."""
    seen = _current.get()
    if seen is None:
        yield
        return
    now = time.perf_counter()
    if seen._open:  # The stage around this one pauses meanwhile.
        outer, since = seen._open[-1]
        seen.seconds[outer] = seen.seconds.get(outer, 0.0) + now - since
    seen._open.append((name, now))
    if seen.progress is not None:
        seen.progress(name)
    try:
        yield
    finally:
        now = time.perf_counter()
        _, since = seen._open.pop()
        seen.seconds[name] = seen.seconds.get(name, 0.0) + now - since
        if seen._open:
            seen._open[-1] = (seen._open[-1][0], now)


def note_tokens(given: object, written: object) -> None:
    """What a model service says it counted. Not every service does."""
    if (seen := _current.get()) is not None:
        seen.input_tokens += given if type(given) is int else 0
        seen.output_tokens += written if type(written) is int else 0
