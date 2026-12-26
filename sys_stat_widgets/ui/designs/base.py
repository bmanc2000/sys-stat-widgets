"""The design interface, and the shapes a design is drawn with.

A design does not paint. It describes a gadget as a list of shapes, as the mockup does with SVG, and ``paint`` draws
them. Two lists can be compared, so the strip knows exactly which gadgets look different from a second ago.
"""

import math
from dataclasses import dataclass, field
from functools import lru_cache
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPen, QPolygonF

from sys_stat_widgets.colors import Pair
from sys_stat_widgets.ui import theme as themes
from sys_stat_widgets.view import SECONDS, Series, View
from sys_stat_widgets.win32.glass import Shape as Pane

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence
    from datetime import date, datetime

    from sys_stat_widgets.colors import Paint
    from sys_stat_widgets.config import GadgetId, Theme
    from sys_stat_widgets.events import Kind
    from sys_stat_widgets.model import Memory
    from sys_stat_widgets.month import Month

HOT = 0.9  # a load above this turns red
PANE_GAP = 6  # between separate panes
_GRAPH_LINE, _GRAPH_FILLING = 1.25, 0.22


@dataclass(frozen=True, slots=True)
class Box:
    x: float
    y: float
    width: float
    height: float
    color: str
    opacity: float = 1
    radius: float = 0
    line: float = 0  # thickness of the outline; 0 fills the box


@dataclass(frozen=True, slots=True)
class Circle:
    x: float
    y: float
    radius: float
    color: str
    line: float = 0  # thickness of the outline; 0 fills the circle


@dataclass(frozen=True, slots=True)
class Arc:
    """Part of a circle. Degrees run clockwise from the top."""

    x: float
    y: float
    radius: float
    start: float
    end: float
    color: str
    width: float
    round: bool = True  # the ends, which then reach past start and end by half the width


@dataclass(frozen=True, slots=True)
class Line:
    x1: float
    y1: float
    x2: float
    y2: float
    color: str
    width: float
    opacity: float = 1
    round: bool = False


@dataclass(frozen=True, slots=True)
class Ramp:
    """Colors from the one of nothing, at the height ``low``, to that of everything, at ``high``."""

    pair: Pair
    low: float
    high: float


@dataclass(frozen=True, slots=True)
class Path:
    points: tuple[tuple[float, float], ...]
    color: str
    opacity: float = 1
    line: float = 0  # thickness; 0 fills the outline
    ramp: Ramp | None = None  # instead of the color


@dataclass(frozen=True, slots=True)
class Graph:
    """One unbroken stretch of a graph: a line, and a fainter filling down (or up) to ``base``."""

    points: tuple[tuple[float, float], ...]
    base: float
    color: str
    ramp: Ramp | None = None  # instead of the color


@dataclass(frozen=True, slots=True)
class Text:
    x: float
    y: float  # of the baseline
    text: str
    color: str = "ink"
    size: int = 11
    weight: int = 400
    align: str = "left"  # which part of the text is at x: left, center or right
    spacing: float = 0
    lead: str = ""  # drawn before the text, in its own colour
    lead_color: str = ""

    @property
    def width(self) -> float:
        return themes.text_width(self.lead + self.text, self.size, self.weight, self.spacing)


type Shape = Arc | Box | Circle | Graph | Line | Path | Text


@dataclass(frozen=True, slots=True)
class Span:
    """The action that sets how many minutes the graphs show."""

    minutes: int


@dataclass(frozen=True, slots=True)
class OpenIn:
    """The action that opens a day in the calendar its events are from."""

    kind: Kind
    day: date


@dataclass(frozen=True, slots=True)
class OpenDay:
    """The action that opens a day in the calendar app, wherever a click on the day itself does something else."""

    day: date


@dataclass(frozen=True, slots=True)
class Rows:
    """The action that makes room for this many events of each calendar."""

    count: int


@dataclass(frozen=True, slots=True)
class Pin:
    """The action that pins a program to the lists, or unpins it."""

    name: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class Spot:
    """A part of a drawing that can be clicked."""

    x: float
    y: float
    width: float
    height: float
    # Months to move, 0 for the current month; or a day, to open or to keep.
    action: int | date | Span | OpenDay | OpenIn | Pin | Rows

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


@dataclass(frozen=True, slots=True)
class Zone:
    """A part of a gadget with a pop-up of its own, such as a day in a chart, or a switch in the strip itself."""

    x: float
    y: float
    width: float
    height: float
    key: str
    apart: bool = False  # like a gadget of its own: the pop-up opens beside it, and it is not marked
    switch: bool = False  # a click changes a setting

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x < self.x + self.width and self.y <= y < self.y + self.height


@dataclass(frozen=True, slots=True)
class Drawing:
    width: float
    height: float
    shapes: tuple[Shape, ...]
    spots: tuple[Spot, ...] = ()  # a gadget that has any answers clicks and the wheel itself
    zones: tuple[Zone, ...] = ()
    panes: tuple[Pane, ...] = ()  # the glass of its parts, where each has its own instead of one for the gadget


@dataclass(frozen=True, slots=True)
class Browsing:
    """What the user is doing with a calendar that is used in the strip itself."""

    month: Month | None = None  # None: the current one
    hovered: bool = False
    under_pointer: Spot | None = None


@dataclass(frozen=True, slots=True)
class Place:
    """Where a gadget is, with the glass around it if it has its own pane."""

    gadget: GadgetId
    x: float
    y: float
    width: float
    height: float
    inset: float = 0  # from there to the gadget's drawing


@dataclass(frozen=True, slots=True)
class Layout:
    width: float
    height: float
    places: tuple[Place, ...]
    panes: tuple[Pane, ...]  # the glass behind the gadgets


_NOT_BROWSING = Browsing()


class Design(Protocol):
    thickness: int  # when upright

    def draw(self, gadget: GadgetId, vertical: bool, view: View, browsing: Browsing = _NOT_BROWSING) -> Drawing | None:
        """The gadget's size and shapes, or ``None`` if this PC has nothing to show in it."""
        ...

    def arrange(self, drawings: Sequence[tuple[GadgetId, Drawing]], vertical: bool) -> Layout: ...


def paint(p: QPainter, shapes: Sequence[Shape], theme: Theme) -> None:
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    for s in shapes:
        match s:
            case Box():
                _outline_or_fill(p, themes.color(theme, s.color, s.opacity), s.line)
                p.drawRoundedRect(QRectF(s.x, s.y, s.width, s.height), s.radius, s.radius)
            case Text():
                _paint_text(p, s, theme)
            case Line():
                cap = Qt.PenCapStyle.RoundCap if s.round else Qt.PenCapStyle.FlatCap
                p.setPen(QPen(themes.color(theme, s.color, s.opacity), s.width, Qt.PenStyle.SolidLine, cap))
                p.drawLine(QLineF(s.x1, s.y1, s.x2, s.y2))
            case Arc():
                cap = Qt.PenCapStyle.RoundCap if s.round else Qt.PenCapStyle.FlatCap
                p.setPen(QPen(themes.color(theme, s.color), s.width, Qt.PenStyle.SolidLine, cap))
                p.setBrush(Qt.BrushStyle.NoBrush)
                box = QRectF(s.x - s.radius, s.y - s.radius, 2 * s.radius, 2 * s.radius)
                # Qt counts sixteenths of a degree, anticlockwise from the right.
                p.drawArc(box, round((90 - s.start) * 16), round((s.start - s.end) * 16))
            case Circle():
                _outline_or_fill(p, themes.color(theme, s.color), s.line)
                p.drawEllipse(QPointF(s.x, s.y), s.radius, s.radius)
            case Graph():
                points = [QPointF(x, y) for x, y in s.points]
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(_color_of(s, _GRAPH_FILLING, theme))
                p.drawPolygon([QPointF(points[0].x(), s.base), *points, QPointF(points[-1].x(), s.base)])
                _outline_or_fill(p, _color_of(s, 1, theme), _GRAPH_LINE)
                p.drawPolyline(points)
            case Path():
                _outline_or_fill(p, _color_of(s, s.opacity, theme), s.line)
                points = QPolygonF([QPointF(x, y) for x, y in s.points])
                if s.line:
                    p.drawPolyline(points)
                else:
                    p.drawPolygon(points)


def paint_pane(p: QPainter, pane: Pane, theme: Theme, opacity: float) -> None:
    """One piece of glass: the tint, and a bright line just inside its edge."""
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(themes.color(theme, "tint", opacity))
    p.drawRoundedRect(QRectF(pane.x, pane.y, pane.width, pane.height), pane.radius, pane.radius)
    p.setPen(QPen(themes.color(theme, "edge"), 1))
    p.setBrush(Qt.BrushStyle.NoBrush)
    radius = max(pane.radius - 0.5, 0)
    p.drawRoundedRect(QRectF(pane.x + 0.5, pane.y + 0.5, pane.width - 1, pane.height - 1), radius, radius)


def _color_of(s: Graph | Path, opacity: float, theme: Theme) -> QColor | QBrush:
    return themes.color(theme, s.color, opacity) if s.ramp is None else _gradient(s.ramp, opacity, theme)


@lru_cache(maxsize=128)
def _gradient(ramp: Ramp, opacity: float, theme: Theme) -> QBrush:
    """Treat the result as read-only: it is shared."""
    gradient = QLinearGradient(0, ramp.low, 0, ramp.high)
    for at, name in ramp.pair.stops():
        gradient.setColorAt(at, themes.color(theme, name, opacity))
    return QBrush(gradient)


def _outline_or_fill(p: QPainter, c: QColor | QBrush, line: float) -> None:
    if line:
        flat, joined = Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin
        p.setPen(QPen(c, line, Qt.PenStyle.SolidLine, flat, joined))
        p.setBrush(Qt.BrushStyle.NoBrush)
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)


def _paint_text(p: QPainter, s: Text, theme: Theme) -> None:
    p.setFont(themes.font_for(s.lead + s.text, s.size, s.weight, s.spacing))
    x = s.x
    if s.align != "left":
        x -= s.width / (2 if s.align == "center" else 1)
    if s.lead:
        _paint_words(p, QPointF(x, s.y), s.lead, s.lead_color, theme)
        x += themes.text_width(s.lead, s.size, s.weight, s.spacing)
    _paint_words(p, QPointF(x, s.y), s.text, s.color, theme)


def _paint_words(p: QPainter, at: QPointF, text: str, color: str, theme: Theme) -> None:
    for c in themes.text_colors(theme, color):
        p.setPen(c)
        p.drawText(at, text)


# --- parts used by several gadgets ------------------------------------------------------------


def separate_panes(
    drawings: Sequence[tuple[GadgetId, Drawing]], vertical: bool, padding: float, radius: Callable[[GadgetId], float]
) -> Layout:
    """Each gadget on glass of its own, with gaps between them."""
    at = across = 0.0
    places = []
    for gadget, d in drawings:
        width, height = d.width + 2 * padding, d.height + 2 * padding
        places.append(Place(gadget, 0 if vertical else at, at if vertical else 0, width, height, padding))
        at += (height if vertical else width) + PANE_GAP
        across = max(across, width if vertical else height)
    length = max(at - PANE_GAP, 1)
    across = max(across, 1)
    panes: list[Pane] = []
    for place, (gadget, d) in zip(places, drawings, strict=True):
        left, top = place.x + padding, place.y + padding
        panes += (pane._replace(x=left + pane.x, y=top + pane.y) for pane in d.panes)
        if not d.panes:
            panes.append(Pane(place.x, place.y, place.width, place.height, radius(gadget)))
    return Layout(*((across, length) if vertical else (length, across)), tuple(places), tuple(panes))


def head(width: float, label: str, value: str) -> list[Shape]:
    return [Text(0, 10, label, "dim"), Text(width, 10, value, weight=600, align="right")]


def baseline(top: float, line: float, size: int) -> float:
    """Where a browser puts the baseline of a line of Segoe UI: the text's height is centred in the line."""
    # In half pixels, which is what the mockup was compared at.
    ascent, descent = round(size * 2 * 1.079), round(size * 2 * 0.251)
    return top + (math.floor((line * 2 - ascent - descent) / 2) + ascent) / 2


def clock_face(now: datetime, x: float, y: float, radius: float, second_hand: bool) -> list[Shape]:
    """A clock with its centre at ``x``, ``y``."""

    def point(distance: float, degrees: float) -> tuple[float, float]:
        angle = math.radians(degrees - 90)
        return round(x + distance * math.cos(angle), 2), round(y + distance * math.sin(angle), 2)

    shapes: list[Shape] = [Circle(x, y, radius, "edge", 1)]
    for i in range(12):
        quarter = i % 3 == 0
        inner = radius - radius * (0.2 if quarter else 0.1)
        ends = (*point(radius - 1, i * 30), *point(inner, i * 30))
        shapes.append(Line(*ends, "ink", 2 if quarter else 1, 1 if quarter else 0.6))
    hour = now.hour % 12 + now.minute / 60
    hands = [(hour * 30, 0.5, radius * 0.085, "ink"), (now.minute * 6, 0.78, radius * 0.055, "ink")]
    if second_hand:
        hands.append((now.second * 6, 0.84, 1.2, "mark"))
    for degrees, length, width, color in hands:
        ends = (*point(radius * length * -0.16, degrees), *point(radius * length, degrees))
        shapes.append(Line(*ends, color, width, round=True))
    return [*shapes, Circle(x, y, radius * 0.06, "mark")]


def load_color(load: float, pair: Pair | None = None) -> str:
    if pair is not None:
        return pair.at(load)
    return "hot" if load > HOT else "load"


def bar(x: float, y: float, width: float, height: float, load: float | None, pair: Pair | None = None) -> list[Shape]:
    track = Box(x, y, width, height, "track", 1, height / 2)
    if load is None:
        return [track]
    filled = round(max(height, width * load), 1)
    return [track, Box(x, y, filled, height, load_color(load, pair), 1, height / 2)]


def memory_bar(
    x: float, y: float, width: float, height: float, memory: Memory | None, pair: Pair | None
) -> list[Shape]:
    """What is in use, and after it what only serves as a cache, if that is known."""
    load = memory.used / memory.total if memory else None
    if memory is None or memory.free is None:
        return bar(x, y, width, height, load, pair)
    used = round(width * load, 1)
    cached = max(round(width * (1 - load - memory.free / memory.total), 1) - 1, 0)
    return [
        *bar(x, y, width, height, None),
        Box(x, y, used, height, load_color(load, pair), 1, height / 2),
        Box(x + used + 1, y, cached, height, *(("ink", 0.38) if pair else ("in", 1))),
    ]


def _painted(paint: Paint, base: float, full: float) -> tuple[str, Ramp | None]:
    """The color of a graph, or its gradient from ``base`` to where its scale is ``full``."""
    return (paint.low, Ramp(paint, base, round(full, 2))) if isinstance(paint, Pair) else (paint, None)


def area(values: Series, x: float, y: float, width: float, height: float, top: float, paint: Paint) -> list[Shape]:
    """A graph standing on the line at ``y``, or hanging from it if ``height`` is negative. Unknown values are gaps."""
    color, ramp = _painted(paint, y, y - height)
    shapes: list[Shape] = []
    run: list[tuple[float, float]] = []
    for i, value in enumerate((*values, None)):
        if value is not None:
            at = round(x + i * width / (SECONDS - 1), 1)
            run.append((at, round(y - min(max(value / top, 0), 1) * height, 1)))
            continue
        if len(run) > 1:
            outline = ((run[0][0], y), *run, (run[-1][0], y))
            shapes += [Path(outline, color, 0.28, 0, ramp), Path(tuple(run), color, 1, 1.5, ramp)]
        run = []
    return shapes


def runs(
    values: Iterable[float], x: float, base: float, step: float, tall: float, top: float, paint: Paint, full: float = 0
) -> list[Graph]:
    """A graph, a point every ``step``, on ``base``: standing if ``tall`` is negative, or else hanging. NaN is a gap.

    ``full`` is the value with the high color, if that is not ``top``: two graphs on one scale can differ in height.
    """
    color, ramp = _painted(paint, base, base + tall * (full or top) / top)
    shapes: list[Graph] = []
    run: list[tuple[float, float]] = []
    for i, value in enumerate(values):
        if value == value:  # not NaN
            run.append((round(x + i * step, 1), round(base + min(value, top) * tall / top, 1)))
        elif run:
            if len(run) > 1:
                shapes.append(Graph(tuple(run), base, color, ramp))
            run = []
    if len(run) > 1:
        shapes.append(Graph(tuple(run), base, color, ramp))
    return shapes


def shortened(text: str, room: float, size: int, weight: int = 400) -> str:
    """On one line, and cut with an ellipsis where it is too long."""
    text = " ".join(text[:300].split())
    if themes.text_width(text, size, weight) <= room:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if themes.text_width(text[:middle].rstrip() + "…", size, weight) <= room:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + "…"


def flow_top(incoming: Series, outgoing: Series) -> float:
    return max((20, *(v for v in (*incoming, *outgoing) if v is not None)))


def flow(
    incoming: Series,
    outgoing: Series,
    x: float,
    y: float,
    width: float,
    height: float,
    paints: tuple[Paint, Paint] = ("in", "out"),
) -> list[Shape]:
    """Two graphs back to back on one scale: incoming above the line at ``y``, outgoing below."""
    top = flow_top(incoming, outgoing)
    return [
        *area(incoming, x, y - 0.5, width, height, top, paints[0]),
        *area(outgoing, x, y + 0.5, width, -height, top, paints[1]),
    ]


GUTTER = 10  # left of a graph of the network, for these letters


def letters(x: float, y: float, above: float, below: float) -> list[Shape]:
    """Which half of a graph of the network is download and which is upload. The halves meet at ``y``."""
    return [
        Text(x, y - max(2, above / 2 - 3), "D", "dim", 9),
        Text(x, y + max(8, below / 2 + 4), "U", "dim", 9),
    ]


def arrow_colors(view: View, down: float, up: float) -> tuple[str, str]:
    """Of the two directions, whose speeds are these parts of the scale."""
    first, second = view.directions
    return tuple(paint.at(part) if isinstance(paint, Pair) else paint for paint, part in ((first, down), (second, up)))
