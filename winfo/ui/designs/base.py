"""The design interface, and the shapes a design is drawn with.

A design does not paint. It describes a gadget as a list of shapes, as the mockup does with SVG, and ``paint`` draws
them. Two lists can be compared, so the strip knows exactly which gadgets look different from a second ago.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPen, QPolygonF

from winfo.ui import theme as themes
from winfo.view import SECONDS, Series, View

if TYPE_CHECKING:
    from collections.abc import Sequence

    from winfo.config import GadgetId, Theme
    from winfo.win32.glass import Shape as Pane

HOT = 0.9  # a load above this turns red


@dataclass(frozen=True, slots=True)
class Box:
    x: float
    y: float
    width: float
    height: float
    color: str
    opacity: float = 1
    radius: float = 0


@dataclass(frozen=True, slots=True)
class Circle:
    x: float
    y: float
    radius: float
    color: str
    line: float = 0  # thickness of the outline; 0 fills the circle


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
class Path:
    points: tuple[tuple[float, float], ...]
    color: str
    opacity: float = 1
    line: float = 0  # thickness; 0 fills the outline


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


type Shape = Box | Circle | Line | Path | Text


@dataclass(frozen=True, slots=True)
class Drawing:
    width: float
    height: float
    shapes: tuple[Shape, ...]


@dataclass(frozen=True, slots=True)
class Place:
    gadget: GadgetId
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True, slots=True)
class Layout:
    width: float
    height: float
    places: tuple[Place, ...]
    panes: tuple[Pane, ...]  # the glass behind the gadgets


class Design(Protocol):
    thickness: int

    def draw(self, gadget: GadgetId, vertical: bool, view: View) -> Drawing | None:
        """The gadget's size and shapes, or ``None`` if this PC has nothing to show in it."""
        ...

    def arrange(self, drawings: Sequence[tuple[GadgetId, Drawing]], vertical: bool) -> Layout: ...


def paint(p: QPainter, shapes: Sequence[Shape], theme: Theme) -> None:
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    for s in shapes:
        match s:
            case Box():
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(themes.color(theme, s.color, s.opacity))
                p.drawRoundedRect(QRectF(s.x, s.y, s.width, s.height), s.radius, s.radius)
            case Text():
                _paint_text(p, s, theme)
            case Line():
                cap = Qt.PenCapStyle.RoundCap if s.round else Qt.PenCapStyle.FlatCap
                p.setPen(QPen(themes.color(theme, s.color, s.opacity), s.width, Qt.PenStyle.SolidLine, cap))
                p.drawLine(QLineF(s.x1, s.y1, s.x2, s.y2))
            case Circle():
                _outline_or_fill(p, s.color, 1, s.line, theme)
                p.drawEllipse(QPointF(s.x, s.y), s.radius, s.radius)
            case Path():
                _outline_or_fill(p, s.color, s.opacity, s.line, theme)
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


def _outline_or_fill(p: QPainter, color: str, opacity: float, line: float, theme: Theme) -> None:
    c = themes.color(theme, color, opacity)
    if line:
        flat, joined = Qt.PenCapStyle.FlatCap, Qt.PenJoinStyle.RoundJoin
        p.setPen(QPen(c, line, Qt.PenStyle.SolidLine, flat, joined))
        p.setBrush(Qt.BrushStyle.NoBrush)
    else:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)


def _paint_text(p: QPainter, s: Text, theme: Theme) -> None:
    p.setFont(themes.font(s.size, s.weight, s.spacing))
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


def load_color(load: float) -> str:
    return "hot" if load > HOT else "load"


def bar(x: float, y: float, width: float, height: float, load: float | None) -> list[Shape]:
    track = Box(x, y, width, height, "track", 1, height / 2)
    if load is None:
        return [track]
    filled = round(max(height, width * load), 1)
    return [track, Box(x, y, filled, height, load_color(load), 1, height / 2)]


def area(values: Series, x: float, y: float, width: float, height: float, top: float, color: str) -> list[Shape]:
    """A graph standing on the line at ``y``, or hanging from it if ``height`` is negative. Unknown values are gaps."""
    shapes: list[Shape] = []
    run: list[tuple[float, float]] = []
    for i, value in enumerate((*values, None)):
        if value is not None:
            at = round(x + i * width / (SECONDS - 1), 1)
            run.append((at, round(y - min(max(value / top, 0), 1) * height, 1)))
            continue
        if len(run) > 1:
            outline = ((run[0][0], y), *run, (run[-1][0], y))
            shapes += [Path(outline, color, 0.28), Path(tuple(run), color, 1, 1.5)]
        run = []
    return shapes


def flow(incoming: Series, outgoing: Series, x: float, y: float, width: float, height: float) -> list[Shape]:
    """Two graphs back to back on one scale: incoming above the line at ``y``, outgoing below."""
    top = max((20, *(v for v in (*incoming, *outgoing) if v is not None)))
    return [
        *area(incoming, x, y - 0.5, width, height, top, "in"),
        *area(outgoing, x, y + 0.5, width, -height, top, "out"),
    ]
