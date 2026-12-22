"""What happened while one question was worked on, kept apart from every other question."""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field


@dataclass(slots=True)
class Observation:
    model_calls: int = 0
    degraded: set[str] = field(default_factory=set)  # Parts of the search that were unavailable.


_current: ContextVar[Observation | None] = ContextVar("ragdev_observation", default=None)


@contextmanager
def observing() -> Iterator[Observation]:
    seen = Observation()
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
