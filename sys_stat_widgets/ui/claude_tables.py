"""The pop-ups of Claude's gadgets: up to two tables, with colors and totals, and a note below them."""

from itertools import zip_longest
from typing import TYPE_CHECKING

from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs.base import Box, Drawing, Shape, Text, baseline
from sys_stat_widgets.ui.tables import LEFT, LINE, SIZE, TOP

if TYPE_CHECKING:
    from sys_stat_widgets.claude.details import Details, Table

_ROW = LINE + 4
_COLUMN_GAP = 16
_SWATCH, _SWATCH_GAP = 8, 7
_TABLE_GAP = 8
_FOOTNOTE_GAP = 7
_FOOTNOTE_WIDTH = 330


def draw_claude_details(details: Details, least_width: float = 0) -> Drawing:
    shapes: list[Shape] = [Text(LEFT, baseline(TOP, LINE, SIZE), details.title, size=SIZE, weight=600)]
    inner = _width(details.title, 600)
    y = TOP + LINE
    gap = 6
    tables = [t for t in (details.table, details.second) if t is not None and (t.rows or t.header)]
    widths = [_widths(t) for t in tables]
    if len({len(w) for w in widths}) == 1:  # the same columns, so they line up
        widths = [[max(w) for w in zip(*widths, strict=True)]] * len(tables)
    for table, columns in zip(tables, widths, strict=True):
        more, width, height = _draw_table(table, columns, y + gap)
        shapes += more
        inner = max(inner, width)
        y += gap + height
        gap = _TABLE_GAP
    if details.footnote:
        y += _FOOTNOTE_GAP
        for line in wrap(details.footnote, _FOOTNOTE_WIDTH):
            shapes.append(Text(LEFT, baseline(y, LINE, SIZE), line, "dim", SIZE))
            inner = max(inner, _width(line))
            y += LINE
    return Drawing(max(least_width, inner + 2 * LEFT), y + TOP, tuple(shapes))


def _lines(table: Table) -> list[tuple[tuple[str, ...], str, int, str]]:
    """The cells of each line, their color, weight and swatch."""
    lines = [(table.header, "dim", 400, "")] if table.header else []
    return lines + [(r.cells, "ink", 600 if r.total else 400, r.swatch) for r in table.rows]


def _widths(table: Table) -> list[float]:
    """Of its columns, with the gap before each."""
    lines = _lines(table)

    def cell_width(column: int, text: str, weight: int, swatch: str) -> float:
        before = _COLUMN_GAP if column else (_SWATCH + _SWATCH_GAP if swatch else 0)
        return before + _width(text, weight)

    return [
        max(cell_width(i, text, weight, swatch) for text, (_, _, weight, swatch) in zip(column, lines, strict=True))
        for i, column in enumerate(zip_longest(*(cells for cells, *_ in lines), fillvalue=""))
    ]


def _draw_table(table: Table, widths: list[float], top: float) -> tuple[list[Shape], float, float]:
    """Its shapes, width and height. The first column is on the left; the others line up on the right."""
    lines = _lines(table)
    whole = sum(widths)
    shapes: list[Shape] = []
    first_row = len(lines) - len(table.rows)
    for i, (cells, color, weight, swatch) in enumerate(lines):
        y = top + i * _ROW
        base = baseline(y + 2, LINE, SIZE)
        if i >= first_row and table.rows[i - first_row].total:
            shapes.append(Box(LEFT, y, whole, 1, "track"))
        if swatch:
            shapes.append(Box(LEFT, base - _SWATCH, _SWATCH, _SWATCH, swatch, 1, 2))
        for column, cell in enumerate(cells):
            if column:
                shapes.append(Text(LEFT + sum(widths[: column + 1]), base, cell, color, SIZE, weight, "right"))
            else:
                x = LEFT + (_SWATCH + _SWATCH_GAP if swatch else 0)
                shapes.append(Text(x, base, cell, color, SIZE, weight))
    return shapes, whole, len(lines) * _ROW


def wrap(text: str, width: float) -> list[str]:
    """The lines of ``text``. A single word that is wider than ``width`` stays whole."""
    lines = []
    for paragraph in text.splitlines():
        line = ""
        for word in paragraph.split():
            longer = f"{line} {word}" if line else word
            if line and _width(longer) > width:
                lines.append(line)
                line = word
            else:
                line = longer
        lines.append(line)
    return lines


def _width(text: str, weight: int = 400) -> float:
    return themes.text_width(text, SIZE, weight)
