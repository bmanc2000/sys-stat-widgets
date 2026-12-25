"""The month in the strip of Dials and Panels: every day can be clicked, and the arrows show while the pointer is there.

Laid out as ``calHTML`` and ``.cal`` in the mockup.
"""

import calendar
from datetime import date
from typing import TYPE_CHECKING

from sys_stat_widgets.month import Month
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs.base import Box, Browsing, Drawing, Shape, Spot, Text, baseline

if TYPE_CHECKING:
    from sys_stat_widgets.view import View

_HEADER, _LETTERS, _ROW = 14, 10, 12
_ARROW = 16
HEIGHT = _HEADER + _LETTERS + 6 * _ROW


def draw_compact_month(view: View, width: float, browsing: Browsing) -> Drawing:
    today = view.now.date()
    month = browsing.month or Month.of(today)
    shapes: list[Shape] = []
    spots: list[Spot] = []

    def spot(x: float, y: float, w: float, h: float, action: int | date) -> None:
        spots.append(Spot(x, y, w, h, action))
        if spots[-1] == browsing.under_pointer:
            shapes.append(Box(x, y, w, h, "track", 1, 4))

    title = f"{calendar.month_abbr[month.month]} {month.year}"
    title_width = min(themes.text_width(title, 11) + 4, width - 2 * _ARROW)
    for x, w, text, size, move in (
        (0, _ARROW, "\N{SINGLE LEFT-POINTING ANGLE QUOTATION MARK}", 13, -1),
        ((width - title_width) / 2, title_width, title, 11, 0),
        (width - _ARROW, _ARROW, "\N{SINGLE RIGHT-POINTING ANGLE QUOTATION MARK}", 13, 1),
    ):
        spot(x, 0, w, _HEADER, move)
        if browsing.hovered or not move:
            shapes.append(Text(x + w / 2, baseline(0, _HEADER, size), text, size=size, align="center"))

    column_width = width / 7
    for i, letter in enumerate("SMTWTFS"):
        at = (i + 0.5) * column_width
        shapes.append(Text(at, baseline(_HEADER, _LETTERS, 9), letter, "dim", 9, align="center"))
    for day in range(1, month.days + 1):
        row, column = divmod(day + month.first_column - 1, 7)
        when = date(month.year, month.month, day)
        x, y = column * column_width, _HEADER + _LETTERS + row * _ROW
        if when == today:
            shapes.append(Box(x, y, column_width, _ROW, "mark", 1, 4))
            spots.append(Spot(x, y, column_width, _ROW, when))
        else:
            spot(x, y, column_width, _ROW, when)
        color, weight = ("on_mark", 700) if when == today else ("ink", 400)
        shapes.append(Text(x + column_width / 2, baseline(y, _ROW, 10), str(day), color, 10, weight, "center"))
    return Drawing(width, HEIGHT, tuple(shapes), tuple(spots))
