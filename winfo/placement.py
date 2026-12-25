"""Where the strip, its toolbar and its flyout go. Pure geometry: no Windows, no Qt.

All rectangles share one coordinate system in which displays may lie left of or above the main one, so coordinates can
be negative. Sizes are in the display's own units: a display at 150% is as large as its scaled size.
"""

import math
from collections import Counter
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from winfo.config import Edge

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

SNAP = 44  # how near the pointer must be to an edge to dock there
HIGHLIGHT = 5  # thickness of the bar that marks that edge
MARGIN = 16  # room a docked strip leaves free along its edge before it starts to shrink
MIN_SCALE = 0.75
_TOOLBAR_GAP = 2
_TOOLBAR_INSET = 4
_FLYOUT_GAP = 12
_FLYOUT_GAP_PAST_TOOLBAR = 42
_FLYOUT_MARGIN = 4
_AT = " @ "  # between a display's name and the output it is connected to


@dataclass(frozen=True, slots=True)
class Rect:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    def distance(self, x: float, y: float) -> float:
        """How far a point is outside; 0 if it is inside."""
        dx = max(self.x - x, 0, x - (self.right - 1))
        dy = max(self.y - y, 0, y - (self.bottom - 1))
        return math.hypot(dx, dy)

    def union(self, other: Rect) -> Rect:
        """The smallest rectangle that holds both."""
        x, y = min(self.x, other.x), min(self.y, other.y)
        return Rect(x, y, max(self.right, other.right) - x, max(self.bottom, other.bottom) - y)

    def overlaps(self, other: Rect) -> bool:
        return self.x < other.right and other.x < self.right and self.y < other.bottom and other.y < self.bottom


@dataclass(frozen=True, slots=True)
class Display:
    identity: str  # hardware identity, see ``identify``
    area: Rect
    work: Rect  # the area without the taskbar
    primary: bool = False
    pixels: float = 1  # physical pixels per unit: 1.5 at 150%
    name: str = ""  # as people know it


def identify(manufacturer: str, model: str, serial: str, output: str) -> str:
    """A name for a display that stays the same when displays are renumbered.

    ``output`` is Windows' name for the connection. It is part of the name of a display without a serial number, whether
    or not another one like it is connected: the name must not change when that one comes or goes.
    """
    parts = [p.strip() for p in (manufacturer, model, serial)]
    if not parts[2].strip("0"):  # some displays report zeros
        parts[2] = ""
    if not any(parts[1:]):
        return output
    name = "/".join(p for p in parts if p)
    return name if parts[2] else name + _AT + output


def unique(displays: Iterable[tuple[Display, str]]) -> tuple[Display, ...]:
    """Tell apart displays that report the same serial number by adding their outputs, given as the second value."""
    displays = list(displays)
    seen = Counter(d.identity for d, _ in displays)
    return tuple(
        replace(d, identity=d.identity + _AT + output) if seen[d.identity] > 1 else d for d, output in displays
    )


def match_display(displays: Sequence[Display], identity: str) -> Display | None:
    """The connected display with this identity, or else one of the same name at another output."""
    if not identity:
        return None
    name = identity.partition(_AT)[0]
    return next(
        (d for d in displays if d.identity == identity),
        next((d for d in displays if d.identity.partition(_AT)[0] == name), None),
    )


def find_display(displays: Sequence[Display], identity: str) -> Display:
    """The display with this identity; the main one if it is not connected or no display is named."""
    return match_display(displays, identity) or next((d for d in displays if d.primary), displays[0])


def display_at(displays: Sequence[Display], x: float, y: float) -> Display:
    """The display a point is on, or the nearest one."""
    return min(displays, key=lambda d: d.area.distance(x, y))


def snap(displays: Sequence[Display], x: float, y: float) -> tuple[Display, Edge | None]:
    """The display under the pointer, and the edge the strip would dock to if dropped here.

    Edges are those of the work area. A pointer over the taskbar counts as being at that edge.
    """
    display = display_at(displays, x, y)
    work = display.work
    near = {
        Edge.LEFT: x - work.x,
        Edge.RIGHT: work.right - x,
        Edge.TOP: y - work.y,
        Edge.BOTTOM: work.bottom - y,
    }
    edge = min(near, key=near.__getitem__)
    return display, edge if near[edge] < SNAP else None


def is_vertical(edge: Edge) -> bool:
    return edge not in (Edge.TOP, Edge.BOTTOM)


def highlight(work: Rect, edge: Edge) -> Rect:
    """The bar that marks an edge while dragging."""
    if is_vertical(edge):
        x = work.right - HIGHLIGHT if edge is Edge.RIGHT else work.x
        return Rect(x, work.y, HIGHLIGHT, work.height)
    y = work.bottom - HIGHLIGHT if edge is Edge.BOTTOM else work.y
    return Rect(work.x, y, work.width, HIGHLIGHT)


def fit(length: Callable[[int], float], count: int, room: float) -> tuple[int, float]:
    """How many of ``count`` gadgets fit in ``room``, and at what scale. ``length`` gives the length of the first n.

    Shrinks to 75% at most, then leaves gadgets out from the end. One gadget always stays.
    """
    room = max(room - MARGIN, 1)
    for n in range(count, 0, -1):
        scale = min(1.0, room / max(length(n), 1))
        if scale >= MIN_SCALE:
            return n, scale
    return min(count, 1), MIN_SCALE


def dock(work: Rect, edge: Edge, width: int, height: int) -> Rect:
    """In the middle of an edge, touching it."""
    x = work.x + (work.width - width) // 2
    y = work.y + (work.height - height) // 2
    if edge is Edge.LEFT:
        x = work.x
    elif edge is Edge.RIGHT:
        x = work.right - width
    elif edge is Edge.TOP:
        y = work.y
    elif edge is Edge.BOTTOM:
        y = work.bottom - height
    return keep_inside(Rect(x, y, width, height), work)


def float_at(display: Display, x: int, y: int, width: int, height: int) -> Rect:
    """At a position counted from the display's top left corner, moved inside the work area if needed."""
    return keep_inside(Rect(display.area.x + x, display.area.y + y, width, height), display.work)


def keep_inside(rect: Rect, area: Rect, margin: int = 0) -> Rect:
    """If it is larger than the area, its top left corner is what stays in view."""
    x = max(min(rect.x, area.right - margin - rect.width), area.x + margin)
    y = max(min(rect.y, area.bottom - margin - rect.height), area.y + margin)
    return replace(rect, x=x, y=y)


def place_toolbar(strip: Rect, width: int, height: int, work: Rect, vertical: bool) -> Rect:
    """Beside the strip, on the side with room for it."""
    if vertical:
        x = strip.x - width - _TOOLBAR_GAP
        if x < work.x:
            x = strip.right + _TOOLBAR_GAP
        return keep_inside(Rect(x, strip.y + _TOOLBAR_INSET, width, height), work)
    y = strip.y - height - _TOOLBAR_GAP
    if y < work.y:
        y = strip.bottom + _TOOLBAR_GAP
    return keep_inside(Rect(strip.x + _TOOLBAR_INSET, y, width, height), work)


def place_flyout(gadget: Rect, width: int, height: int, toolbar: Rect, work: Rect, vertical: bool) -> Rect:
    """Beside the gadget, further away where it would otherwise cover the toolbar."""

    def beside(gap: int) -> Rect:
        if vertical:
            x, y = gadget.x - width - gap, gadget.y
            if x < work.x + _FLYOUT_MARGIN:
                x = gadget.right + gap
        else:
            x, y = gadget.x, gadget.y - height - gap
            if y < work.y + _FLYOUT_MARGIN:
                y = gadget.bottom + gap
        return keep_inside(Rect(x, y, width, height), work, _FLYOUT_MARGIN)

    near = beside(_FLYOUT_GAP)
    return beside(_FLYOUT_GAP_PAST_TOOLBAR) if near.overlaps(toolbar) else near
