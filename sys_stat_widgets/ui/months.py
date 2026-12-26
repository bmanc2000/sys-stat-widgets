"""The calendar's flyout: three months, and the events of one day. ``calFly`` in mockups/index.html.

Where three months do not fit beside each other they go below each other, and on a very small display there is one.
"""

import calendar
from datetime import date
from typing import TYPE_CHECKING

from sys_stat_widgets.events import Column, Kind, State
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.ui.designs.base import (
    Box,
    Circle,
    Drawing,
    OpenDay,
    OpenIn,
    Rows,
    Shape,
    Spot,
    Text,
    baseline,
    shortened,
)
from sys_stat_widgets.ui.tables import LEFT, LINE, SIZE, TOP

if TYPE_CHECKING:
    from sys_stat_widgets.month import Month

_COLUMN, _ROW = 30, 26  # of a day
_WIDTH = 7 * _COLUMN
_HEADER, _LETTERS = 28, 18
_ARROW = 26
_DAYS = _HEADER + 4 + _LETTERS  # from the top of a month to its first week
_HEIGHT = _DAYS + 6 * _ROW
_ACROSS, _DOWN = 22, 12  # between months
_OUTLINE = 1.5  # around the day that is kept
_SMALLEST = 0.75  # rather other places for the months than a smaller scale than this
BACK_A_YEAR, BACK, AHEAD, AHEAD_A_YEAR = "«", "‹", "›", "»"  # noqa: RUF001

# Of the part with the events, ``.ev`` in mockups/google-events.html, layout A.
_LEAST = 150  # height, with the line above it
_ABOVE = 10  # on both sides of that line
_BETWEEN = 26  # columns
_BADGE = 18
_SMALL = 12
_SMALL_LINE = _SMALL * 1.45
_NAME = LINE + 4
_EVENT, _MORE = LINE + 4, _SMALL_LINE + 4
_OVER = 6  # how far the mark of a row under the pointer goes beyond its text
_BUTTON_OVER = 3  # around the text of a button in such a row: there is little space where it is narrow

NAMES = {Kind.GOOGLE: "Google Calendar", Kind.OUTLOOK: "Outlook"}
NOTES = {
    State.READY: "No events",
    State.READING: "Reading events\N{HORIZONTAL ELLIPSIS}",
    State.CLOSED: "Open Outlook to see events",
    State.UNREACHABLE: "Outlook can't be reached now",
    State.REFUSED: "Outlook does not let sys-stat-widgets read events",
    State.GONE: "The link to the calendar no longer works",
    State.SIGN_IN: "Sign in again in sys-stat-widgets' settings",
    State.FAILED: "Events can't be read now",
}


class _Page:
    """Shapes and spots as they are laid out."""

    def __init__(self, under_pointer: Spot | None) -> None:
        self.shapes: list[Shape] = []
        self.spots: list[Spot] = []
        self._under_pointer = under_pointer

    def add(self, *shapes: Shape) -> None:
        self.shapes += shapes

    def spot(self, x: float, y: float, width: float, height: float, action: object, marked: str = "") -> None:
        """Something to click. ``marked`` is the colour behind it; without one it shows when the pointer is on it."""
        spot = Spot(x, y, width, height, action)
        self.spots.append(spot)
        if not marked and spot == self._under_pointer:
            marked = "track"
        if marked:
            self.add(Box(x, y, width, height, marked, 1, 4))

    def button(self, right: float, y: float, label: str, action: object) -> float:
        """A small text to click, up to ``right``. Gives where it starts."""
        end = right - _BUTTON_OVER
        left = end - themes.text_width(label, _SMALL) - _BUTTON_OVER
        self.spot(left, y, right - left, _MORE, action)
        self.add(Text(end, baseline(y + 2, _SMALL_LINE, _SMALL), label, size=_SMALL, align="right"))
        return left


def draw_months(
    month: Month,
    today: date,
    day: date,
    columns: tuple[Column, ...],
    room: tuple[float, float],
    under_pointer: Spot | None = None,
    rows: int = 0,
    least: float = 0,
    kept: date | None = None,
) -> Drawing:
    """``month`` with the one before and the one after, and the events of ``day`` if there are calendars to show.
    ``rows`` is how many events of each calendar the user asked to see; 0: the usual few.
    ``least`` is a height not to go below, where there is room for it.
    ``kept`` is ``day`` if it stays listed wherever the pointer goes, which is shown.
    """
    across, down = _arrange(columns, room)
    width = across * (_WIDTH + _ACROSS) - _ACROSS
    height = down * (_HEIGHT + _DOWN) - _DOWN
    page = _Page(under_pointer)
    count = across * down
    for i in range(count):
        at = LEFT + i % across * (_WIDTH + _ACROSS), TOP + i // across * (_HEIGHT + _DOWN)
        arrows = i == 0, i == across - 1
        _draw_month(page, month.move(i - count // 2), today, day if columns else None, kept, columns, at, arrows)
    beside = across > 1
    limit = fits = _limit(beside)

    def total_height(limit: int) -> float:
        return TOP + height + _events_height(columns, beside, limit) + TOP

    # The tallest that is not drawn smaller than with the usual few.
    tallest = room[1] / min(1, room[0] / (width + 2 * LEFT), room[1] / total_height(limit))
    if columns:
        most = max(c.most for c in columns)
        fits = max((n for n in range(limit, most + 1) if total_height(n) <= tallest), default=limit)
        limit = max(limit, min(rows, fits))
        _draw_events(page, day, columns, TOP + height + _ABOVE, width, beside, limit, fits)
    total = max(total_height(limit), min(least, tallest))
    return Drawing(width + 2 * LEFT, total, tuple(page.shapes), tuple(page.spots))


def _arrange(columns: tuple[Column, ...], room: tuple[float, float]) -> tuple[int, int]:
    """Months across and down."""

    def scale(across: int, down: int) -> float:
        width = across * (_WIDTH + _ACROSS) - _ACROSS + 2 * LEFT
        events = _events_height(columns, across > 1, _limit(across > 1))
        height = down * (_HEIGHT + _DOWN) - _DOWN + events + 2 * TOP
        return min(room[0] / width, room[1] / height)

    ways = ((3, 1), (1, 3), (1, 1))
    return next((way for way in ways if scale(*way) >= _SMALLEST), ways[-1])


def _draw_month(
    page: _Page,
    month: Month,
    today: date,
    chosen: date | None,
    kept: date | None,
    columns: tuple[Column, ...],
    at: tuple[float, float],
    arrows: tuple[bool, bool],
) -> None:
    left, top = at

    def button(x: float, width: float, text: str, months: int, size: int = SIZE) -> None:
        page.spot(x, top, width, _HEADER, months)
        page.add(Text(x + width / 2, baseline(top + 1, 26, size), text, size=size, align="center"))

    back, ahead = arrows
    if back:
        button(left, _ARROW, BACK_A_YEAR, -12)
        button(left + _ARROW, _ARROW, BACK, -1)
    button(left + 2 * _ARROW, _WIDTH - 4 * _ARROW, month.title, 0, 14)
    if ahead:
        button(left + _WIDTH - 2 * _ARROW, _ARROW, AHEAD, 1)
        button(left + _WIDTH - _ARROW, _ARROW, AHEAD_A_YEAR, 12)
    letters = baseline(top + _HEADER + 4, _LETTERS, 12)
    for i, letter in enumerate("SMTWTFS"):
        page.add(Text(left + (i + 0.5) * _COLUMN, letters, letter, "dim", 12, align="center"))
    for number in range(1, month.days + 1):
        row, column = divmod(number + month.first_column - 1, 7)
        day = date(month.year, month.month, number)
        x, y = left + column * _COLUMN, top + _DAYS + row * _ROW
        page.spot(x, y, _COLUMN, _ROW, day, "mark" if day == today else "track" if day == chosen else "")
        if day == kept:
            # Today is filled with that color already, so there the outline is a gap just inside its edge.
            color, inset = ("on_mark", 1) if day == today else ("mark", 0)
            inset += _OUTLINE / 2
            page.add(Box(x + inset, y + inset, _COLUMN - 2 * inset, _ROW - 2 * inset, color, 1, 4 - inset, _OUTLINE))
        color, weight = ("on_mark", 700) if day == today else ("ink", 400)
        page.add(Text(x + _COLUMN / 2, baseline(y, 26, SIZE), str(number), color, SIZE, weight, "center"))
        with_events = [c.kind for c in columns if c.on(day)]
        # Told apart by shape as well as colour: 4 px each, 2 px between them.
        start = x + _COLUMN / 2 - (6 * len(with_events) - 2) / 2
        for i, kind in enumerate(with_events):
            shade, dot = "on_mark" if day == today else str(kind), start + 6 * i
            if kind is Kind.GOOGLE:
                page.add(Circle(dot + 2, y + _ROW - 4, 2, shade))
            else:
                page.add(Box(dot, y + _ROW - 6, 4, 4, shade))


def _limit(beside: bool) -> int:
    """Events shown of one calendar, unless more are asked for."""
    return 4 if beside else 3


def _events_height(columns: tuple[Column, ...], beside: bool, limit: int) -> float:
    """The same for every day, so that nothing moves on the way to one."""
    if not columns:
        return 0
    heights = [
        _NAME
        + (LINE if c.late and not beside else 0)  # which has a line of its own there
        + (max(c.most, 1) * _EVENT if c.most <= limit else limit * _EVENT + _MORE)
        for c in columns
    ]
    lists = max(heights) if beside else sum(heights) + (len(heights) - 1) * _ABOVE
    return _ABOVE + max(_LEAST, 1 + _ABOVE + LINE + 6 + lists)


def _draw_events(
    page: _Page,
    day: date,
    columns: tuple[Column, ...],
    y: float,
    width: float,
    beside: bool,
    limit: int,
    fits: int,
) -> None:
    title = f"{calendar.day_name[day.weekday()]}, {calendar.month_name[day.month]} {day.day}"
    page.add(
        Box(LEFT, y, width, 1, "track"), Text(LEFT, baseline(y + 1 + _ABOVE, LINE, SIZE), title, size=SIZE, weight=600)
    )
    page.button(LEFT + width + _OVER, y + 1 + _ABOVE + (LINE - _MORE) / 2, "Open", OpenDay(day))
    y += 1 + _ABOVE + LINE + 6
    needed = max(len(c.on(day)) for c in columns)
    more = None  # the button for more rows, if more fit
    if fits > limit:
        more = "Show all" if needed <= fits else "Show more", Rows(needed)
    if beside:
        wide = (width - _BETWEEN * (len(columns) - 1)) / len(columns)
        for i, column in enumerate(columns):
            _draw_column(page, day, column, LEFT + i * (wide + _BETWEEN), y, wide, limit, more)
    else:
        for column in columns:
            y = _draw_column(page, day, column, LEFT, y, width, limit, more, narrow=True) + _ABOVE


def _draw_column(
    page: _Page,
    day: date,
    column: Column,
    x: float,
    y: float,
    width: float,
    limit: int,
    more: tuple[str, Rows] | None,
    narrow: bool = False,
) -> float:
    """One calendar's events. Gives where they end."""
    kind, name = column.kind, NAMES[column.kind]
    middle = y + LINE / 2
    if kind is Kind.GOOGLE:
        page.add(Circle(x + _BADGE / 2, middle, _BADGE / 2, kind))
    else:
        page.add(Box(x, middle - _BADGE / 2, _BADGE, _BADGE, kind, 1, 4))
    letter = baseline(middle - 5.5, 11, 11)
    page.add(
        Text(x + _BADGE / 2, letter, name[0], f"on_{kind}", 11, 700, "center"),
        Text(x + _BADGE + 8, baseline(y, LINE, SIZE), name, size=SIZE, weight=600),
    )
    small = baseline(middle - _SMALL_LINE / 2, _SMALL_LINE, _SMALL)
    if column.late and narrow:
        y += LINE
        small = baseline(y, _SMALL_LINE, _SMALL)
    if column.late:
        page.add(
            Text(x if narrow else x + width, small, column.late, "late", _SMALL, align="left" if narrow else "right")
        )
    y += _NAME

    action = OpenIn(kind, day)
    times = 62 if narrow else 70
    found = column.on(day)
    for event in found[:limit]:
        page.spot(x - _OVER, y, width + 2 * _OVER, _EVENT, action)
        base = baseline(y + 2, LINE, SIZE)
        room = width - times - 8
        if not narrow:
            room -= 8
            if event.calendar:
                of = shortened(event.calendar, width / 3, _SMALL)
                page.add(Text(x + width, baseline(y + 2, _SMALL_LINE, _SMALL), of, "dim", _SMALL, align="right"))
                room -= themes.text_width(of, _SMALL)
        page.add(Text(x, base, event.label(day), "dim", SIZE))
        page.add(Text(x + times + 8, base, shortened(event.title, room, SIZE), size=SIZE))
        y += _EVENT
    if len(found) > limit:
        base = baseline(y + 2, _SMALL_LINE, _SMALL)
        right = x + width + _OVER  # of the row that opens the app
        text = f"{len(found) - limit} more in {name}"
        if more:
            label, rows = more
            right = page.button(right, y, label, rows)
            if narrow:
                text = shortened(text, right - x, _SMALL)
        page.spot(x - _OVER, y, right - x + _OVER, _MORE, action)
        page.add(Text(x, base, text, "dim", _SMALL))
        y += _MORE
    elif not found:
        if column.covers(day):
            note = NOTES[State.READY]
        elif column.events is not None and column.events.cut(day):
            note = "Too many events to read them all"
        else:  # other months than those that were read last are being read now
            note = NOTES[State.READING if column.state is State.READY else column.state]
        page.add(Text(x, baseline(y, LINE, SIZE), note, "dim", SIZE))
        y += LINE
    return y
