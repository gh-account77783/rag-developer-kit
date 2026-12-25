"""The exact words of a passage that a sentence rests on, so that a reader need not search for them."""
from __future__ import annotations

import re

LONGEST = 1000
MOST = 3  # Pieces for one sentence, when its numbers stand in different places.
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


def _headings(passage: str) -> dict[str, str]:
    """Each row of a table with the row of its column names, which is shown above it."""
    found, first = {}, ""
    for line in passage.strip().splitlines():
        row = " ".join(line.split())
        # A row of a CSV file names its columns itself.
        if not _is_row(line) or re.fullmatch(r"[^|]+: [^|]*( \| [^|]+: [^|]*)*", row):
            first = ""
        elif first:
            found.setdefault(row, first)
        else:
            first = row
    return found


def _named_row(wanted: set[str], pieces: list[str], headings: dict[str, str]) -> str:
    """The one table row that a sentence names: by its first cell, or by two words that stand nowhere else."""
    found: list[tuple[int, str]] = []
    for row in dict.fromkeys(piece for piece in pieces if piece in headings):
        others = set().union(*(_words(piece) for piece in pieces if piece != row))
        own = (_words(row) & wanted) - others
        first = _words(row.split("|")[0])
        if len(own) > 1 or own and first and first <= wanted:
            found.append((len(own), row))
    found.sort(reverse=True)
    return found[0][1] if found and (len(found) == 1 or found[0][0] > found[1][0]) else ""


def _numbers(words: set[str]) -> set[str]:
    return {word for word in words if any(letter.isdigit() for letter in word)}


def quotes(sentence: str, passage: str) -> list[str]:
    """The pieces of the passage that a sentence rests on: usually one, or none when that is not clear.

    Every number of the sentence that the passage holds must be in them. A price without its
    quote is no harm, but a price beside other words is a false proof. The words are exact;
    a line break inside them has become a space.
    """
    wanted = _words(sentence)
    needed = _numbers(wanted) & _words(passage)
    pieces = [(piece, _words(piece) & wanted) for piece in _pieces(passage)]
    headings = _headings(passage)
    # Column names alone prove nothing. They count half, and also for the row that they stand above.
    named = {piece: 0.5 * len(_words(headings[piece]) & wanted - shared) for piece, shared in pieces if piece in headings and shared}
    names = set(headings.values()) if named else set()
    chosen: list[str] = []
    while len(chosen) < MOST and (needed or not chosen):
        best, most, found = "", 0.0, set()
        for piece, shared in pieces:
            if piece in chosen or (needed and not shared & needed):
                continue
            # A number or a code says more than an ordinary word. Of two that share as much, the shorter one.
            weight = len(shared) + len(_numbers(shared)) + 2 * len(shared & needed) - 0.01 * len(piece) / LONGEST
            weight = weight / 2 if piece in names and not shared & needed else weight + named.get(piece, 0)
            if weight > most:
                best, most, found = piece, weight, shared
        if not best or len(found) + len(_numbers(found)) + 2 * named.get(best, 0) < min(2, len(wanted)):
            return []
        chosen.append(best)
        needed -= found
    if needed:
        return []
    # A note such as "An empty cell means no value" is half of the proof. The row it speaks of is the other half.
    if len(chosen) < MOST and not any(_is_row(piece) for piece in chosen):
        row = _named_row(wanted, [piece for piece, _ in pieces], headings)
        chosen = [row, *chosen] if row else chosen
    return chosen


def line_of(words: str, text: str) -> int | None:
    """The number of the line where these words start, when they stand in one place only."""
    found = [text.count("\n", 0, item.start()) + 1
             for item in re.finditer(r"\s+".join(map(re.escape, words.split())), text)]
    return found[0] if len(found) == 1 else None
