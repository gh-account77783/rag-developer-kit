"""Tables of a PDF page, found by where its text and its ruled lines stand.

A PDF only says where each letter goes. Read one after the other, the cells of a table become a list of
words in which nobody can tell which number belongs to which row. Here the rows are put together again.
Nothing is added or lost: a table takes the place of exactly the same letters in the page's text, and
whatever does not fit perfectly stays as it was read.
"""
from __future__ import annotations

from collections import Counter
from collections.abc import Callable
import ctypes
from itertools import pairwise
import re
import statistics
import unicodedata

MOST_GLYPHS = 20_000  # Of one page. Denser ones are drawings or worse.
MOST_EDGES = 4_000
SEPARATOR = " | "
_BULLET = re.compile(r"[•◦▪‣·*o–-]|\(?\w{1,3}[.)]|\[\w{1,4}\]")

Row = list[str]


class _Line:
    """Words side by side, joined to pieces wherever there is no wide gap."""

    def __init__(self, glyphs: list[tuple]) -> None:
        self.bottom, self.top = min(item[2] for item in glyphs), max(item[3] for item in glyphs)
        self.height = statistics.median(item[3] - item[2] for item in glyphs)
        self.middle = statistics.median((item[2] + item[3]) / 2 for item in glyphs)
        self.pieces: list[tuple[float, float, str]] = []
        self.words = _words(glyphs, self.height)
        for left, right, text in self.words:
            if self.pieces and left - self.pieces[-1][1] < self.height:
                before = self.pieces[-1]
                self.pieces[-1] = (before[0], right, f"{before[2]} {text}")
            else:
                self.pieces.append((left, right, text))


def _words(glyphs: list[tuple], height: float) -> list[tuple[float, float, str]]:
    words: list[tuple[float, float, str]] = []
    for left, right, _, _, letter in sorted(glyphs):
        if words and left - words[-1][1] < 0.2 * height:
            before = words[-1]
            words[-1] = (before[0], max(before[1], right), before[2] + letter)
        else:
            words.append((left, right, letter))
    return words


def _lines(glyphs: list[tuple]) -> list[_Line]:
    """From the top of the page to its end."""
    groups: list[list[tuple]] = []
    middle = height = 0.0
    for glyph in sorted(glyphs, key=lambda item: -(item[2] + item[3])):
        here = (glyph[2] + glyph[3]) / 2
        if groups and middle - here < 0.4 * height:
            groups[-1].append(glyph)
        else:
            groups.append([glyph])
            middle, height = here, glyph[3] - glyph[2]
    lines = [_Line(group) for group in groups]
    # Raised and lowered figures go into the line that they touch.
    for number, line in enumerate(lines):
        near = [other for other in range(max(number - 1, 0), min(number + 2, len(lines))) if other != number
                and line.height < 0.8 * lines[other].height
                and min(line.top, lines[other].top) - max(line.bottom, lines[other].bottom) > 0.3 * line.height]
        if near:
            groups[near[0]], groups[number] = groups[near[0]] + groups[number], []
    return [_Line(group) for group in groups if group]


def _glyphs(raw, page) -> list[tuple]:
    text = page.get_textpage()
    try:
        count = text.count_chars()
        if not 0 < count <= MOST_GLYPHS:
            return []
        found, box = [], raw.FS_RECTF()
        for index in range(count):
            letter = chr(raw.FPDFText_GetUnicode(text, index) or 32)
            if letter.isspace() or not letter.isprintable() or not raw.FPDFText_GetLooseCharBox(text, index, ctypes.byref(box)):
                continue
            if box.right > box.left and box.top > box.bottom:
                found.append((box.left, box.right, box.bottom, box.top, letter))
        return found
    finally:
        text.close()


def _edges(raw, page) -> tuple[list[tuple], list[tuple]]:
    """The straight level and upright lines of a page: (place, start, end)."""
    level, upright = [], []
    x, y = ctypes.c_float(), ctypes.c_float()
    for item in page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH], max_depth=5):
        matrix, corners = item.get_matrix(), []
        for number in range(min(raw.FPDFPath_CountSegments(item), 200)):
            segment = raw.FPDFPath_GetPathSegment(item, number)
            raw.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y))
            point = matrix.on_point(x.value, y.value)
            kind = raw.FPDFPathSegment_GetType(segment)
            if kind == raw.FPDF_SEGMENT_MOVETO:
                corners.append([point])
            elif kind == raw.FPDF_SEGMENT_LINETO and corners:
                corners[-1].append(point)
            elif corners:
                corners.append([point])  # A curve is no edge of a table.
            if corners and raw.FPDFPathSegment_GetClose(segment):
                corners[-1].append(corners[-1][0])
        for points in corners:
            for (left, bottom), (right, top) in pairwise(points):
                if abs(top - bottom) < 1 < abs(right - left):
                    level.append(((top + bottom) / 2, *sorted((left, right))))
                elif abs(right - left) < 1 < abs(top - bottom):
                    upright.append(((left + right) / 2, *sorted((bottom, top))))
        if len(level) + len(upright) > MOST_EDGES:
            return [], []
    return _joined(level), _joined(upright)


def _joined(edges: list[tuple], near: float = 3.0) -> list[tuple]:
    """Pieces of one line, and the two sides of a thick one, as one line."""
    places: list[list[tuple]] = []
    for edge in sorted(edges):
        if places and edge[0] - places[-1][-1][0] < near:
            places[-1].append(edge)
        else:
            places.append([edge])
    joined = []
    for group in places:
        place = sum(item[0] for item in group) / len(group)
        for _, start, end in sorted(group, key=lambda item: item[1]):
            if joined and joined[-1][0] == place and start - joined[-1][2] < near:
                joined[-1] = (place, joined[-1][1], max(end, joined[-1][2]))
            else:
                joined.append((place, start, end))
    return joined


def _grids(level: list[tuple], upright: list[tuple], near: float = 3.0) -> list[tuple[list[float], list[float]]]:
    """Lines that cross each other, as the places of columns and rows."""
    groups = list(range(len(level) + len(upright)))

    def first(item: int) -> int:
        while groups[item] != item:
            groups[item] = item = groups[groups[item]]
        return item
    for number, (y, left, right) in enumerate(level):
        for other, (x, bottom, top) in enumerate(upright, len(level)):
            if left - near <= x <= right + near and bottom - near <= y <= top + near:
                groups[first(number)] = first(other)
    members: dict[int, tuple[set[float], set[float]]] = {}
    for number, edge in enumerate([*level, *upright]):
        members.setdefault(first(number), (set(), set()))[number < len(level)].add(edge[0])
    return [(sorted(across), sorted(down, reverse=True)) for across, down in members.values()
            if len(across) > 2 and len(down) > 2]


def _cells(line: _Line, starts: list[float], whole: bool) -> Row:
    """A line's words by column. In a ruled table every word counts for itself, otherwise pieces do."""
    cells = [""] * len(starts)
    for left, right, text in line.words if whole else line.pieces:
        middle = (left + right) / 2 if not whole else left + min(right - left, line.height) / 2
        column = max(sum(start <= middle for start in starts) - 1, 0)
        cells[column] = f"{cells[column]} {text}".strip()
    return cells


def _ruled(grid: tuple[list[float], list[float]], lines: list[_Line]) -> list[Row]:
    across, down = grid
    rows: list[Row] = []
    for top, bottom in pairwise(down):
        band = [_cells(line, across[:-1], True) for line in lines if bottom < line.middle < top]
        if not band:
            continue
        columns = [[cell for cell in column if cell] for column in zip(*band)]
        if len(band) > 1 and all(len(column) in (0, len(band)) for column in columns) and sum(map(bool, columns)) > 1:
            rows += band  # Rows without a line between them.
        else:
            rows.append(["\n".join(column) for column in columns])
    return rows


def _spread(lines: list[_Line], gap: float) -> list[tuple[float, float]]:
    """The columns that these lines leave room for."""
    found: list[tuple[float, float]] = []
    for left, right, _ in sorted(piece for line in lines for piece in line.pieces):
        if found and left - found[-1][1] < gap:
            found[-1] = (found[-1][0], max(found[-1][1], right))
        else:
            found.append((left, right))
    return found


def _goes_on(row: Row, line: Row) -> bool:
    """Whether a line can be more of the same row. A figure below a figure is a row of its own."""
    return all(re.search(r"[^\W\d_]{2}", cell) for above, cell in zip(row, line) if above and cell)


def _open_rows(lines: list[_Line], starts: list[float]) -> list[Row]:
    """Rows without ruled lines. A line that has nothing in the first column belongs to the row nearest to it."""
    cells = [_cells(line, starts, False) for line in lines]
    gaps = [before.middle - after.middle for before, after in pairwise(lines)]
    rows, start = [], 0
    for number, gap in enumerate([*gaps, None]):
        together = ["\n".join(filter(None, column)) for column in zip(*cells[start:number + 1])]
        if gap is not None and _goes_on(together, cells[number + 1]):
            height = max(lines[number].height, lines[number + 1].height)
            if gap < 0.8 * height:
                continue
            behind = gaps[number + 1] if number + 1 < len(gaps) else gap + 1
            before = gaps[number - 1] if number > start else gap + 1
            if gap < 1.6 * height and (not cells[number + 1][0] and gap <= behind or not cells[number][0] and gap < before):
                continue
        rows.append(together)
        start = number + 1
    return rows


def _is_table(rows: list[Row]) -> bool:
    if len(rows) < 3 or len(rows[0]) < 2:
        return False
    columns = [[cell for cell in column if cell] for column in zip(*rows)]
    if (sum(map(len, columns)) < 0.5 * len(rows) * len(columns)
            or sum(sum(map(bool, row)) > 1 for row in rows) < 0.65 * len(rows)):
        return False
    if len(columns) == 2 and all(_BULLET.fullmatch(cell) for cell in columns[0]):
        return False  # A list.
    # Text in newspaper columns has no short cells.
    return sum(statistics.mean(len(cell.split()) for cell in column) > 5 for column in columns if column) < 2


def _open_tables(lines: list[_Line]) -> list[list[Row]]:
    tables, first = [], 0
    while first < len(lines):
        found, last = None, first + 1
        if len(lines[first].pieces) > 1:
            gap = 0.8 * lines[first].height
            columns = _spread(lines[first:last], gap)
            while (last < len(lines) and lines[last - 1].middle - lines[last].middle < 4 * lines[last].height
                   and len(wider := _spread(lines[first:last + 1], gap)) >= len(columns)):
                columns, last = wider, last + 1
            rows = _open_rows(lines[first:last], [left for left, _ in columns])
            found = rows if _is_table(rows) else None
        if found:
            tables.append(found)
        first = last if found else first + 1
    return tables


def _halves(glyphs: list[tuple], lines: list[_Line]) -> list[list[tuple]]:
    """The two sides of a page that is set in two columns."""
    left, right = min(item[0] for item in glyphs), max(item[1] for item in glyphs)
    if len(lines) < 20:
        return []

    def crossing(place: float) -> int:
        return sum(start - 2 < place < end + 2 for line in lines for start, end, _ in line.pieces)
    middle = min((left + (right - left) * step / 100 for step in range(44, 57)), key=crossing)
    if crossing(middle) > 0.5 * len(lines):
        return []
    return [[item for item in glyphs if (item[0] + item[1]) / 2 < middle],
            [item for item in glyphs if (item[0] + item[1]) / 2 >= middle]]


def page_tables(page) -> list[list[Row]]:
    """What may be the tables of one PDFium page, as rows of cells. The page's text decides, in with_tables."""
    import pypdfium2.raw as raw

    glyphs = _glyphs(raw, page)
    if not glyphs:
        return []
    lines, tables = None, []
    for grid in _grids(*_edges(raw, page)):
        across, down = grid
        inside = [item for item in glyphs if across[0] <= (item[0] + item[1]) / 2 <= across[-1]
                  and down[-1] <= (item[2] + item[3]) / 2 <= down[0]]
        if not inside:
            continue
        within = _lines(inside)
        words = [word for line in within for word in line.words]
        if sum(left + 1 < place < right - 1 for left, right, _ in words for place in across[1:-1]) > len(words) // 20:
            continue  # Lines through words belong to a drawing.
        rows = [row for row in _ruled(grid, within) if any(row)]
        if len(rows) > 1 and sum(any(row[number] for row in rows) for number in range(len(rows[0]))) > 1:
            tables.append(rows)
            taken = set(inside)
            glyphs = [item for item in glyphs if item not in taken]
    if not glyphs:
        return tables
    lines = _lines(glyphs)
    tables += _open_tables(lines)
    for half in _halves(glyphs, lines):
        tables += _open_tables(_lines(half)) if half else []
    return tables


def _letters(text: str) -> list[tuple[str, int]]:
    """Letters and digits only, each with its place, because spaces and signs may be read differently."""
    return [(letter, place) for place, original in enumerate(text)
            for letter in unicodedata.normalize("NFKC", original).casefold() if letter.isalnum()]


def with_tables(text: str, tables: list[list[Row]], readable: Callable[[str], str]) -> list[str | list[Row]]:
    """The page's text with each table in the place of its letters: pieces of text and tables, in order."""
    parts: list[str | list[Row]] = [text]
    for table in tables:
        rows = [[" ".join(readable(cell).split()).replace("|", "/") for cell in row] for row in table]
        rows = [row for row in rows if any(row)]
        wanted = Counter(letter for row in rows for cell in row for letter, _ in _letters(cell))
        for number, part in enumerate(parts):
            if isinstance(part, str) and (place := _stretch(part, wanted)):
                start, end = place
                parts[number:number + 1] = [part[:start], rows, part[end:]]
                break
    return [part for part in parts if not isinstance(part, str) or part.strip()]


def _stretch(text: str, wanted: Counter) -> tuple[int, int] | None:
    """Where these letters stand in the text, in any order but with no other between them."""
    letters, size = _letters(text), wanted.total()
    if not 0 < size <= len(letters):
        return None
    missing = Counter(wanted)
    missing.subtract(letter for letter, _ in letters[:size])
    wrong = sum(count != 0 for count in missing.values())
    for start in range(len(letters) - size + 1):
        if not wrong:
            first, last = letters[start][1], letters[start + size - 1][1] + 1
            while first and not text[first - 1].isspace():
                first -= 1
            while last < len(text) and not text[last].isspace():
                last += 1
            return first, last
        if start + size < len(letters):
            for letter, change in ((letters[start][0], 1), (letters[start + size][0], -1)):
                wrong -= missing[letter] != 0
                missing[letter] += change
                wrong += missing[letter] != 0
    return None
