"""Flyouts made of words: a title with a line of text or a table. Laid out as ``#fly`` in the mockup."""

from typing import TYPE_CHECKING

from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs.base import Drawing, Shape, Text, baseline

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sys_stat_widgets.view import Details

LEFT, TOP = 14, 12  # between the text and the flyout's edge
SIZE = 13
LINE = SIZE * 1.45


def draw_details(details: Details, least_width: float = 0) -> Drawing:
    def width(text: str, weight: int = 400) -> float:
        return themes.text_width(text, SIZE, weight)

    shapes: list[Shape] = [Text(LEFT, baseline(TOP, LINE, SIZE), details.title, size=SIZE, weight=600)]
    inner = width(details.title, 600)
    y = TOP + LINE + 6
    for line in details.text.splitlines():
        shapes.append(Text(LEFT, baseline(y, LINE, SIZE), line, size=SIZE))
        inner = max(inner, width(line))
        y += LINE
    if details.table:
        table, wide, high = draw_table(details.table, LEFT, y)
        shapes += table
        inner = max(inner, wide)
        y += high
    return Drawing(max(least_width, inner + 2 * LEFT), y + TOP, tuple(shapes))


def draw_table(rows: Sequence[Sequence[str]], x: float, y: float) -> tuple[list[Shape], float, float]:
    """The shapes, the width and the height. The first row holds the headings.

    The first column is on the left; the others line up on the right, 16 px apart.
    """
    widths = [
        max(themes.text_width(cell, SIZE) for cell in column) + (16 if i else 0)
        for i, column in enumerate(zip(*rows, strict=True))
    ]
    shapes: list[Shape] = []
    for row, cells in enumerate(rows):
        base = baseline(y + row * (LINE + 4) + 2, LINE, SIZE)
        for column, cell in enumerate(cells):
            at, align = (x + sum(widths[: column + 1]), "right") if column else (x, "left")
            shapes.append(Text(at, base, cell, "ink" if row else "dim", SIZE, align=align))
    return shapes, sum(widths), len(rows) * (LINE + 4)
