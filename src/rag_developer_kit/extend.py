"""Read more file formats, or split text your own way, with a small Python package.

A package names its reader or splitter as an entry point:

    [project.entry-points."rag_developer_kit.readers"]
    html = "my_package:HtmlReader"

    [project.entry-points."rag_developer_kit.splitters"]
    clauses = "my_package:ClauseSplitter"

and the settings ``file_readers = ["html"]`` and ``text_splitter = "clauses"`` turn them on. They are
loaded only in the separate process that reads one file at a time, never in the server itself.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

__all__ = ["CannotRead", "READERS", "SPLITTERS", "Reader", "Section", "Splitter"]

READERS = "rag_developer_kit.readers"
SPLITTERS = "rag_developer_kit.splitters"


@dataclass(frozen=True)
class Section:
    """Text that belongs together, and the place a citation should name, such as "slide 3"."""

    text: str
    place: str


class CannotRead(Exception):
    """Raise this from a reader when the file is damaged or empty. Its message is shown to the administrator."""


class Reader(Protocol):
    """Made without arguments. ``version`` must change whenever the same file would give other text."""

    suffixes: tuple[str, ...]  # For example (".html", ".htm")
    media_type: str  # For example "text/html"
    version: str

    def read(self, path: Path) -> Iterable[Section]:
        """The file's text in reading order."""
        ...


class Splitter(Protocol):
    """Made without arguments. ``version`` must change whenever the same text would be split elsewhere."""

    version: str

    def split(self, text: str, size: int, overlap: int) -> Iterable[tuple[int, int]]:
        """Where each passage of a section starts and ends, in order. ``size`` and ``overlap`` are the settings."""
        ...
