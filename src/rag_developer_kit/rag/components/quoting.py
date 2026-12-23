"""The exact words of a passage that a sentence rests on, so that a reader need not search for them."""
from __future__ import annotations

import re

LONGEST = 1000
_EVERYDAY = frozenset("""a about an and any are as at be been but by can do does for from had has have he her his how if in
    into is it its may must no not of on or our she should so than that the their them then there these they this those to
    under until up was we were what when where which who why will with would you your""".split())


def _words(text: str) -> set[str]:
    return {word for word in re.findall(r"[^\W_]+", text.casefold()) if word not in _EVERYDAY}


_ENDS = re.compile(r"[.!?:][\"'”’)\]]*$")
_STARTS = re.compile(r"([-*•#>]|\(?\w{1,3}[.)])\s")  # A list item or a heading.
# Not after an initial or a short title, such as "Dr.".
_NEXT_SENTENCE = re.compile(r"(?<=[.!?])(?<!\b\w\.)(?<!\b[A-Z][a-z]\.)\s+(?=[^\W\d_])")


def _is_row(line: str) -> bool:
    return "|" in line or "\t" in line


def _continues(before: str, line: str) -> bool:
    """Whether a line goes on where a full line before it was wrapped, as PDF files hold their text."""
    return (bool(before) and not _is_row(before) and not _is_row(line) and not _STARTS.match(line)
            and not _ENDS.search(before) and len(before) >= (20 if line[0].islower() else 45))


def _pieces(passage: str) -> list[str]:
    """Whole sentences, table rows and short lines. What a cut or a lost table layout made incomplete is left out."""
    lines = [line.strip() for line in passage.strip().splitlines()]
    units: list[list[str]] = []
    before = ""
    for line in lines:
        if line and _continues(before, line):
            units[-1].append(line)
        elif line:
            units.append([line])
        before = line
    pieces = []
    for number, unit in enumerate(units):
        text = " ".join(" ".join(unit).split())
        if _is_row(text):
            pieces.append(text)
            continue
        parts = _NEXT_SENTENCE.split(text) if len(unit) > 1 or len(text) > 160 else [text]
        if number == 0 and len(lines) > 1 and text[0].islower():
            parts = parts[1:]  # It began in the passage before.
        if parts and number == len(units) - 1 and len(parts[-1]) > 60 and not _ENDS.search(parts[-1]):
            parts = parts[:-1]  # It goes on in the next passage.
        # A line of a few words may be one cell of a table, which says nothing without its row.
        pieces += [part for part in parts if len(units) == 1 or _ENDS.search(part) or len(part.split()) > 3]
    return [piece for piece in pieces if len(piece) <= LONGEST]


def quote(sentence: str, passage: str) -> str:
    """The piece of the passage that shares most with the sentence, or nothing when none clearly does.

    The words are exact. A line break inside them has become a space.
    """
    wanted = _words(sentence)
    best, most = "", 0.0
    for piece in _pieces(passage):
        shared = _words(piece) & wanted
        # A number or a code says more than an ordinary word.
        weight = sum(2.0 if any(letter.isdigit() for letter in word) else 1.0 for word in shared)
        weight -= 0.01 * len(piece) / LONGEST  # Of two that share as much, the shorter one.
        if weight > most:
            best, most = piece, weight
    return best if most >= min(2.0, len(wanted)) - 0.02 and best else ""


def line_of(words: str, text: str) -> int | None:
    """The number of the line where these words start, when they stand in one place only."""
    found = [text.count("\n", 0, item.start()) + 1
             for item in re.finditer(r"\s+".join(map(re.escape, words.split())), text)]
    return found[0] if len(found) == 1 else None
