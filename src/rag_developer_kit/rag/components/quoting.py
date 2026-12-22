"""The exact words of a passage that a sentence rests on, so that a reader need not search for them."""
from __future__ import annotations

import re

LONGEST = 400
_EVERYDAY = frozenset("""a about an and any are as at be been but by can do does for from had has have he her his how if in
    into is it its may must no not of on or our she should so than that the their them then there these they this those to
    under until up was we were what when where which who why will with would you your""".split())


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[^\W_]+", text.casefold()) if word not in _EVERYDAY}


def _pieces(passage: str) -> list[str]:
    """Lines, and the sentences in long ones, exactly as they are written."""
    pieces = []
    for line in passage.splitlines():
        parts = re.split(r"(?<=[.!?])\s+(?=[^\W\d_])", line.strip()) if len(line) > 160 else [line.strip()]
        pieces += [part for part in parts if part]
    return pieces


def quote(sentence: str, passage: str) -> str:
    """The piece of the passage that shares most with the sentence, or nothing when none clearly does."""
    wanted = _words(sentence)
    best, most = "", 0.0
    for piece in _pieces(passage):
        shared = _words(piece) & wanted
        # A number or a code says more than an ordinary word.
        weight = sum(2.0 if any(letter.isdigit() for letter in word) else 1.0 for word in shared)
        weight -= 0.01 * len(piece) / LONGEST  # Of two that share as much, the shorter one.
        if weight > most:
            best, most = piece, weight
    return best[:LONGEST] if most >= min(2.0, len(wanted)) - 0.02 and best else ""


def line_of(words: str, text: str) -> int | None:
    """The line number where these words stand, when they stand in one place only."""
    found = [number for number, line in enumerate(text.splitlines(), 1) if words[:120] in line]
    return found[0] if len(found) == 1 else None
